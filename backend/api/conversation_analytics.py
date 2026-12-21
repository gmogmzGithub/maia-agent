import uuid

from botocore.exceptions import BotoCoreError, ClientError
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import SessionAuthIsStaff

from datalayer.access import Access
from datalayer.conversation_analytics import TOPICS, relevant_threads, response_types, summary
from datalayer.conversation_archive import archived_message
from datalayer.models import Conversation, ConversationFact

router = Router(auth=SessionAuthIsStaff())


class TopicCorrection(Schema):
    topics: list[str]


def require_admin(request):
    if not Access(request.user).administrator():
        raise HttpError(403, "El archivo requiere acceso de administrador.")


@router.get("/analytics/metrics")
def metrics(request):
    access = Access(request.user)
    if access.administrator():
        return summary()
    if not access.advisor_id:
        raise HttpError(403, "El tablero requiere acceso al CRM.")
    return summary(access.advisor_id)


def archive_rows():
    return ConversationFact.objects.filter(
        archived_at__isnull=False, expires_at__gt=timezone.now(), kind="mensaje"
    )


@router.get("/analytics/archive")
def archive(request, conversation_id: uuid.UUID | None = None, before: int | None = None):
    require_admin(request)
    rows = archive_rows().order_by("-message_id")
    if conversation_id:
        conversation = Conversation.objects.filter(pk=conversation_id).first()
        rows = rows.filter(
            conversation_id__in=relevant_threads(conversation) if conversation else [conversation_id]
        )
    if before:
        rows = rows.filter(message_id__lt=before)
    return {
        "topics": TOPICS,
        "messages": [
            {"id": row.message_id, "conversation_id": row.conversation_id,
             "created_at": row.occurred_at, "channel": row.channel,
             "author": row.detail.get("author"), "topics": row.topics,
             "corrected": row.corrected}
            for row in rows[:50]
        ],
    }


@router.get("/analytics/archive/{message_id}")
def message(request, message_id: int):
    require_admin(request)
    fact = get_object_or_404(archive_rows(), message_id=message_id)
    try:
        payload = archived_message(fact)
    except (ClientError, BotoCoreError):
        raise HttpError(503, "El archivo de conversaciones no está disponible.") from None
    if fact.expires_at <= timezone.now():
        raise HttpError(404, "El mensaje venció.")
    return JsonResponse(payload, headers={"Cache-Control": "private, no-store"})


@router.put("/analytics/archive/{message_id}/topics")
@transaction.atomic
def correct(request, message_id: int, data: TopicCorrection):
    require_admin(request)
    if not data.topics or set(data.topics) - set(TOPICS):
        raise HttpError(422, "Selecciona al menos un tema del catálogo.")
    fact = get_object_or_404(archive_rows().select_for_update(), message_id=message_id)
    if fact.detail.get("author") != "persona":
        raise HttpError(422, "Selecciona una consulta para corregir sus temas.")
    fact.topics = sorted(set(data.topics))
    if "reply_topics" in fact.detail:
        fact.detail["responses"] = response_types(
            fact.topics, fact.detail["reply_topics"], fact.detail["reply_question"],
            fact.detail.get("reply_handoff", False),
        )
    fact.corrected = True
    fact.save(update_fields=["topics", "corrected", "detail"])
    for outcome in ConversationFact.objects.select_for_update().filter(
        detail__question=message_id, expires_at__gt=timezone.now()
    ):
        outcome.detail["from_topics"] = fact.topics
        outcome.save(update_fields=["detail"])
    return {"topics": fact.topics}
