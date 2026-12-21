from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from datalayer.memory import visible_messages
from datalayer.models import Conversation, Message
from datalayer.prospects import is_paused, notice, prepare_declared_phone, record_interest
from datalayer.public_inventory import public_inventory, public_property


def message_output(message):
    return messages_output([message])[0]


def messages_output(messages):
    from datalayer.conversation_retention import message_is_current
    from datalayer.models import WhatsAppDelivery
    from datalayer.public_history import project_messages

    now = timezone.now()
    messages = list(messages)
    for message in messages:
        if not message_is_current(message.created_at, now):
            message.text = ""
            message.properties = []
            message.presentation = None
            message.public_sources = {}
    projections = project_messages(messages)
    statuses = dict(
        WhatsAppDelivery.objects.filter(message_id__in=projections)
        .order_by("message_id", "-created_at", "-pk")
        .distinct("message_id")
        .values_list("message_id", "status")
    )
    return [
        _message_output(message, projections[message.pk], statuses.get(message.pk))
        for message in messages
    ]


def _message_output(message, public, delivery_status):
    return {
        "id": message.pk,
        "role": "advisor" if message.kind == "advisor_reply" else (
            "assistant" if message.display_kind == "card" else message.role
        ),
        "text": "" if message.display_kind == "card" else public["text"],
        "properties": public["properties"] if message.role == "assistant" or message.display_kind == "card" else [],
        "is_error": message.is_error,
        "delivery_status": delivery_status,
        "presentation": public["presentation"],
    }


@transaction.atomic
def receive_message(
    conversation_id, owner_browser_id, text, client_message_id, *, property_id=None, location_region=None, occurred_at=None,
):
    from worker.dispatch import enqueue_conversation

    conversation = Conversation.objects.select_for_update(no_key=True).get(
        id=conversation_id, browser_id=owner_browser_id
    )
    existing = Message.objects.filter(
        conversation=conversation, client_message_id=client_message_id
    ).first()
    if existing:
        return conversation
    prop = None
    if property_id is not None:
        prop = public_inventory().filter(pk=property_id).first()
        if prop is None:
            raise ValidationError({"property_id": "La propiedad ya no está disponible. Revisa otras opciones."})
        text = "Acción de interfaz: la persona pulsó «Me interesa» en la propiedad referenciada. El interés ya quedó registrado."
    already_shown = prop and any(
        card.get("id") == prop.pk
        for previous in visible_messages(conversation).exclude(display_kind="hidden")
        for card in previous.properties
    )
    message = Message.objects.create(
        created_at=occurred_at or timezone.now(),
        conversation=conversation,
        role="user",
        text=text.strip(),
        kind="property_interest" if prop else "text",
        display_kind=("hidden" if already_shown else "card") if prop else "message",
        client_message_id=client_message_id,
        properties=[public_property(prop)] if prop else [],
    )
    if conversation.interest_expressed or conversation.human_requested:
        prepare_declared_phone(conversation)
    conversation.revision += 1
    conversation.pending_since = conversation.pending_since or timezone.now()
    paused = is_paused(conversation)
    if paused:
        conversation.answered_revision = conversation.revision
        conversation.pending_since = None
    fields = ["revision", "answered_revision", "pending_since", "updated_at"]
    if location_region and not conversation.location_region:
        conversation.location_region = location_region
        fields.append("location_region")
    conversation.save(update_fields=fields)
    if prop:
        result = record_interest(conversation, {"property_ids": [prop.pk]})
        if result.get("error"):
            raise ValidationError({"property_id": "La propiedad ya no está disponible. Revisa otras opciones."})
    if paused:
        notice(conversation, "paused_message", f"paused:{message.pk}", message.text[:1000])
    else:
        enqueue_conversation(conversation.pk)
    return conversation


def conversation_output(conversation):
    from datalayer.appointments import appointment_output, proposal_output
    from datalayer.models import AppointmentOperation, AppointmentProposal
    from datalayer.phone_verification import contact_verified
    from datalayer.replies import reply_projection

    proposal = AppointmentProposal.objects.filter(conversation=conversation).first()
    if proposal and AppointmentOperation.objects.filter(request_id=proposal.pk).exists():
        proposal = None
    return {
        **reply_projection(conversation),
        "id": conversation.pk,
        "criteria": conversation.criteria,
        "processing": conversation.revision > conversation.answered_revision
        and not is_paused(conversation),
        "pending_contact": conversation.contact_candidate or None,
        "contact_registered": contact_verified(conversation),
        "contact_verification_simulated": conversation.phone_verification_simulated,
        "automation_paused": is_paused(conversation),
        "human_requested": conversation.human_requested,
        "has_interest": conversation.interest_expressed,
        "followup_permission": conversation.followup_permission,
        "visit_proposal": proposal_output(proposal) if proposal else None,
        "appointments": [
            appointment_output(a)
            for a in conversation.appointments.select_related("property", "advisor").order_by(
                "created_at"
            )
        ],
        "visits_processing": AppointmentOperation.objects.filter(
            appointment__conversation=conversation, status__in=["queued", "running", "verifying"]
        ).exists(),
        "messages": messages_output(visible_messages(conversation).exclude(display_kind="hidden")),
    }
