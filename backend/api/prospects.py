import uuid
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import SessionAuthIsStaff
from pydantic import Field

from api.auth import BrowserAuth, browser_id
from datalayer.access import Access, administrator, advisor_id, scope
from datalayer.conversations import conversation_output
from datalayer.crm import crm_conversation, notification_output, prospect_output
from datalayer.models import (
    Advisor,
    Conversation,
    Message,
    Notification,
    Property,
    Prospect,
    UnconfirmedVisit,
)
from datalayer.prospects import confirm_contact, prepare_contact, save_advisor, update_prospect
from datalayer.schemas import (
    AdvisorInput,
    AdvisorOutput,
    ConfirmContactInput,
    ContactInput,
    ConversationOutput,
    CRMConversation,
    NotificationOutput,
    PauseInput,
    ProspectDetail,
    ProspectOutput,
    ProspectUpdate,
)

crm = Router(auth=SessionAuthIsStaff())
chat = Router(auth=BrowserAuth())


@chat.post("/{conversation_id}/contact/prepare", response=ConversationOutput)
def prepare_website_contact(request, conversation_id: uuid.UUID, data: ContactInput):
    with transaction.atomic():
        conversation = get_object_or_404(
            Conversation.objects.select_for_update(),
            pk=conversation_id,
            browser_id=browser_id(request),
        )
        result = prepare_contact(conversation, data.model_dump())
        if result.get("error"):
            raise HttpError(
                409,
                result.get(
                    "detail", "Primero indica la propiedad que te interesa o solicita un asesor."
                ),
            )
        return conversation_output(conversation)


@chat.post("/{conversation_id}/contact/confirm", response=ConversationOutput)
def confirm_website_contact(request, conversation_id: uuid.UUID, data: ConfirmContactInput):
    get_object_or_404(Conversation, pk=conversation_id, browser_id=browser_id(request))
    return conversation_output(confirm_contact(conversation_id, browser_id(request), data))


@crm.get("/advisors", response=list[AdvisorOutput])
def advisors(request):
    rows = Advisor.objects.order_by("name")
    if administrator(request.user):
        return list(rows)
    return [{"id": a.pk, "name": a.name, "whatsapp": a.whatsapp, "is_default": a.is_default,
             "telegram_chat_id": a.telegram_chat_id if a.pk == advisor_id(request.user) else ""} for a in rows]


@crm.post("/advisors", response=AdvisorOutput)
def create_advisor(request, data: AdvisorInput):
    return save_advisor(data)


@crm.put("/advisors/{advisor_id}", response=AdvisorOutput)
def edit_advisor(request, advisor_id: int, data: AdvisorInput):
    return save_advisor(data, get_object_or_404(Advisor, pk=advisor_id))


@crm.get("/configuration", response=dict)
def configuration(request):
    return {"telegram_configured": bool(settings.TELEGRAM_BOT_TOKEN)}


@crm.get("/prospects", response=list[ProspectOutput])
def prospects(request):
    rows = Prospect.objects.prefetch_related(
        Prefetch("properties", Property.objects.only("pk"), to_attr="read_properties"),
    )
    return [prospect_output(p) for p in scope(rows, request.user, "prospect").order_by("-updated_at")]


@crm.get("/prospects/{prospect_id}", response=ProspectDetail)
def prospect_detail(request, prospect_id: int):
    return prospect_output(get_object_or_404(Prospect, pk=prospect_id), detail=True)


@crm.put("/prospects/{prospect_id}", response=ProspectDetail)
def edit_prospect(request, prospect_id: int, data: ProspectUpdate):
    get_object_or_404(Prospect, pk=prospect_id)
    return prospect_output(update_prospect(prospect_id, data, request.user), detail=True)


@crm.get("/requests", response=list[CRMConversation])
def human_requests(request):
    return [
        crm_conversation(c)
        for c in scope(Conversation.objects.filter(human_requested=True, prospect__isnull=True), request.user, "conversation").order_by(
            "-updated_at"
        )
    ]


@crm.get("/conversations/{conversation_id}", response=CRMConversation)
def staff_conversation(request, conversation_id: uuid.UUID):
    return crm_conversation(get_object_or_404(Conversation, pk=conversation_id))


@crm.put("/conversations/{conversation_id}/pause", response=CRMConversation)
def pause_anonymous_conversation(request, conversation_id: uuid.UUID, data: PauseInput):
    with transaction.atomic():
        conversation = get_object_or_404(
            Conversation.objects.select_for_update(), pk=conversation_id
        )
        if data.automation_paused != conversation.automation_paused:
            conversation.automation_paused = data.automation_paused
            conversation.revision += 1
            conversation.answered_revision = conversation.revision
            conversation.pending_since = None
            conversation.save(
                update_fields=[
                    "automation_paused",
                    "revision",
                    "answered_revision",
                    "pending_since",
                    "updated_at",
                ]
            )
        return crm_conversation(conversation)


@crm.post("/notifications/{notification_id}/retry", response=NotificationOutput)
def retry_notification(request, notification_id: int):
    from worker.dispatch import enqueue_notification

    with transaction.atomic():
        notification = get_object_or_404(
            Notification.objects.select_for_update(), pk=notification_id
        )
        from datalayer.deliveries import can_retry
        if not can_retry(notification):
            raise HttpError(
                409, "No se reenvían avisos entregados, en proceso o con resultado incierto."
            )
        notification.status = "pending"
        notification.save(update_fields=["status", "updated_at"])
        enqueue_notification(notification.pk)
        return notification_output(notification)




class AdvisorReply(Schema):
    text: str = Field(min_length=1, max_length=2000)
    request_id: uuid.UUID


@crm.post("/conversations/{conversation_id}/reply", response=CRMConversation)
def advisor_reply(request, conversation_id: uuid.UUID, data: AdvisorReply):
    with transaction.atomic():
        conversation = get_object_or_404(Conversation.objects.select_for_update(), pk=conversation_id)
        Access(request.user).require_record(conversation, "conversation")
        existing = conversation.messages.filter(client_message_id=data.request_id).first()
        text = data.text.strip()
        if not text:
            raise HttpError(422, "Escribe una respuesta.")
        if existing:
            if existing.kind != "advisor_reply" or existing.text != text:
                raise HttpError(409, "La solicitud ya se usó para otro mensaje.")
            return crm_conversation(conversation)
        if conversation.channel == "whatsapp" and (
            not conversation.last_whatsapp_at or conversation.last_whatsapp_at <= timezone.now() - timedelta(hours=24)
        ):
            raise HttpError(409, "Terminó la ventana de respuesta de WhatsApp.")
        if not conversation.human_requested:
            raise HttpError(409, "Esta conversación no tiene una solicitud de atención humana.")
        via_whatsapp = conversation.channel == "whatsapp"
        if via_whatsapp and conversation.whatsapp_deliveries.filter(
            revision=conversation.revision, message__kind="advisor_reply",
            status__in=["queued", "sending", "sent", "uncertain"],
        ).exists():
            raise HttpError(409, "La respuesta anterior sigue pendiente de confirmar en WhatsApp.")
        message = Message.objects.create(conversation=conversation, role="assistant", kind="advisor_reply",
                                         text=text, client_message_id=data.request_id)
        from datalayer.conversation_analytics import actor_advisor
        from datalayer.models import ConversationFact

        ConversationFact.objects.filter(message_id=message.pk).update(
            advisor_id=actor_advisor(request.user)
        )
        conversation.human_requested = via_whatsapp
        conversation.human_request_acknowledged = via_whatsapp
        if not via_whatsapp:
            conversation.human_requested_at = None
        conversation.revision += 1
        conversation.answered_revision = conversation.revision
        conversation.pending_since = None
        conversation.save(update_fields=["human_requested", "human_requested_at", "human_request_acknowledged", "revision", "answered_revision", "pending_since", "updated_at"])
        if via_whatsapp:
            from datalayer.whatsapp import queue_reply
            queue_reply(conversation, message)
        return crm_conversation(conversation)


class VisitReview(Schema):
    message_id: int
    property_id: int
    outcome: str = Field(min_length=1, max_length=500)


@crm.post("/conversations/{conversation_id}/review-visit", response=dict)
def review_unconfirmed_visit(request, conversation_id: uuid.UUID, data: VisitReview):
    with transaction.atomic():
        conversation = get_object_or_404(Conversation.objects.select_for_update(), pk=conversation_id)
        Access(request.user).require_record(conversation, "conversation")
        outcome = data.outcome.strip()
        if not outcome:
            raise HttpError(422, "Registra qué ocurrió con la visita.")
        updated = UnconfirmedVisit.objects.filter(conversation=conversation, property_id=data.property_id,
            message_id=data.message_id, due_at__lte=timezone.now(), reviewed_at__isnull=True).update(
                reviewed_at=timezone.now(), reviewer=request.user, outcome=outcome)
    return {"reviewed": bool(updated)}
