import uuid

from botocore.exceptions import BotoCoreError, ClientError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404
from ninja import Router, Schema
from ninja.errors import HttpError
from ninja.security import SessionAuthIsStaff

from datalayer.access import Access
from datalayer.conversation_analytics import relevant_threads
from datalayer.conversation_archive import read_archived
from datalayer.conversation_metrics import summary
from datalayer.conversation_projection import TOPICS, correct_topics
from datalayer.conversation_retention import archived_facts
from datalayer.models import Conversation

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


@router.get("/analytics/archive")
def archive(request, conversation_id: uuid.UUID | None = None, before: int | None = None):
    require_admin(request)
    rows = archived_facts().order_by("-message_id")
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
    fact = get_object_or_404(archived_facts(), message_id=message_id)
    try:
        payload = read_archived(fact)
    except (ClientError, BotoCoreError):
        raise HttpError(503, "El archivo de conversaciones no está disponible.") from None
    if payload is None:
        raise HttpError(404, "El mensaje venció.")
    return JsonResponse(payload, headers={"Cache-Control": "private, no-store"})


@router.put("/analytics/archive/{message_id}/topics")
def correct(request, message_id: int, data: TopicCorrection):
    require_admin(request)
    try:
        topics = correct_topics(message_id, data.topics)
    except ValueError as error:
        raise HttpError(422, str(error)) from None
    if topics is None:
        raise Http404
    return {"topics": topics}
