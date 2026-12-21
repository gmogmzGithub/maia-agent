"""Archive and project conversation facts on independent retry paths."""

import json
import logging
from collections import Counter

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from datalayer.conversation_analytics import (
    LINKED_OUTCOMES,
    contributions,
    duration_band,
    metric_values,
    relevant_threads,
    response_types,
    topics_for,
)
from datalayer.conversation_archive import object_key, object_store, remove_object
from datalayer.models import (
    Conversation,
    ConversationFact,
    ConversationMetric,
    Message,
    WhatsAppDelivery,
    WhatsAppEvent,
)

logger = logging.getLogger(__name__)
BATCH = 500


def classify():
    now = timezone.now()
    matching = ConversationFact.objects.filter(classified_at=None).order_by("recorded_at")
    for fact in matching[:BATCH]:
        with transaction.atomic():
            fact = ConversationFact.objects.select_for_update().get(pk=fact.pk)
            if fact.classified_at:
                continue
            message = Message.objects.filter(pk=fact.message_id).first() if fact.message_id else None
            if message and not fact.corrected:
                fact.topics = topics_for(message.text)
            if fact.kind in LINKED_OUTCOMES:
                link_outcome(fact)
            fact.classified_at = now
            fact.save(update_fields=["topics", "detail", "classified_at"])



def link_outcome(fact):
    conversation = Conversation.objects.filter(pk=fact.conversation_id).first()
    if conversation is None:
        return
    scope = ConversationFact.objects.filter(conversation_id__in=relevant_threads(conversation))
    source = None
    if fact.kind in {"visita_confirmada", "visita_cancelada"}:
        request = scope.filter(
            kind="visita_solicitada", detail__appointment=fact.detail.get("appointment"),
        ).first()
        if request:
            source = request.detail.get("question")
    else:
        source = scope.filter(
            kind="mensaje", detail__author="persona", occurred_at__lte=fact.occurred_at,
        ).order_by("-occurred_at", "-message_id").values_list("message_id", flat=True).first()
    if source:
        question = scope.filter(message_id=source).first()
        if question:
            fact.detail["question"] = source
            fact.detail["from_topics"] = question.topics

def archive():
    if not settings.CONVERSATION_ARCHIVE_BUCKET:
        return
    now = timezone.now()
    rows = ConversationFact.objects.filter(
        kind="mensaje", archived_at=None, expires_at__gt=now
    ).order_by("recorded_at")
    try:
        store = object_store()
        for fact in rows[:BATCH]:
            message = Message.objects.filter(pk=fact.message_id).first()
            if message:
                store.put_object(
                    Bucket=settings.CONVERSATION_ARCHIVE_BUCKET, Key=object_key(fact),
                    ContentType="application/json",
                    Body=json.dumps({
                        "text": message.text, "author": fact.detail["author"],
                        "created_at": fact.occurred_at.isoformat(),
                    }, ensure_ascii=False).encode(),
                )
                ConversationFact.objects.filter(pk=fact.pk).update(archived_at=timezone.now())
    except (ClientError, BotoCoreError):
        logger.warning("Conversation archive unavailable", exc_info=True)


def compact_fact(fact):
    for metric, seconds in contributions(fact):
        period, advisor, channel, participant, metric = metric_values(fact, metric)
        row, _ = ConversationMetric.objects.select_for_update().get_or_create(
            period=period, advisor_key=advisor, channel=channel,
            participant=participant, metric=metric,
        )
        bands = Counter(row.duration_bands)
        if seconds is not None:
            bands[duration_band(seconds)] += 1
        ConversationMetric.objects.filter(pk=row.pk).update(
            count=F("count") + 1, total_seconds=F("total_seconds") + (seconds or 0),
            duration_bands=dict(bands),
        )


def purge():
    if not settings.CONVERSATION_RETENTION_ENABLED:
        return
    if not settings.CONVERSATION_ARCHIVE_BUCKET:
        raise ValueError("No se puede purgar sin configurar el bucket del archivo.")
    now = timezone.now()
    due = ConversationFact.objects.filter(expires_at__lte=now, classified_at__isnull=False)
    store = object_store() if settings.CONVERSATION_ARCHIVE_BUCKET and due.filter(
        kind="mensaje"
    ).exists() else None
    for key in due.order_by("expires_at").values_list("pk", flat=True)[:BATCH]:
        with transaction.atomic():
            fact = ConversationFact.objects.select_for_update().filter(pk=key).first()
            if not fact:
                continue
            if store and fact.message_id:
                remove_object(store, fact)
            compact_fact(fact)
            if fact.message_id:
                Message.objects.filter(pk=fact.message_id).update(
                    text="", properties=[], presentation=None, continuity=None, public_sources={}
                )
                WhatsAppDelivery.objects.filter(message_id=fact.message_id).update(payload={})
            fact.delete()
    # Provider envelopes can contain the full original text.
    from datalayer.conversation_analytics import visible_since
    from datalayer.models import Execution, Notification

    cutoff = visible_since(now)
    WhatsAppEvent.objects.filter(received_at__lte=cutoff).exclude(payload={}).update(payload={})
    Notification.objects.filter(created_at__lte=cutoff).exclude(
        summary="", payload={}
    ).update(summary="", payload={})
    Execution.objects.filter(created_at__lte=cutoff).exclude(tool_events=[]).update(tool_events=[])


def maintain():
    from datalayer.conversation_history import import_history

    import_history(BATCH)
    classify()
    project_replies()
    archive()
    try:
        purge()
    except (ClientError, BotoCoreError):
        logger.warning("Conversation retention could not remove archived objects", exc_info=True)


def record_wait(reply, beginning, end, kind, advisor_id, suffix=""):
    from datalayer.conversation_analytics import register_fact

    if end < beginning.occurred_at:
        return
    fact = register_fact(
        f"{kind}:{reply.message_id}:{suffix}", kind, end,
        channel=beginning.channel, participant="prospecto", advisor_id=advisor_id,
        detail={"seconds": int((end - beginning.occurred_at).total_seconds())},
    )
    ConversationFact.objects.filter(pk=fact.pk, classified_at=None).update(
        classified_at=timezone.now()
    )


def resolve_waits(reply, message, end):
    threads = relevant_threads(message.conversation)
    earlier = ConversationFact.objects.filter(
        conversation_id__in=threads, occurred_at__lte=reply.occurred_at,
    ).exclude(pk=reply.pk).order_by("occurred_at", "message_id", "pk")
    previous = earlier.filter(kind="mensaje", detail__reply_projected=True).last()
    pending = earlier.filter(kind="mensaje", detail__author="persona")
    if previous:
        from django.db.models import Q

        pending = pending.filter(
            Q(occurred_at__gt=previous.occurred_at)
            | Q(occurred_at=previous.occurred_at, message_id__gt=previous.message_id)
        )
    first = pending.first()
    if first:
        record_wait(reply, first, end, "espera_respuesta", first.advisor_id)
        for question in pending:
            if question.classified_at is None:
                continue
            clarification = message.text.rstrip().endswith("?")
            handoff = earlier.filter(
                kind="solicitud_humana", occurred_at__gte=question.occurred_at
            ).exists()
            question.detail["responses"] = response_types(
                question.topics, reply.topics, clarification, handoff
            )
            question.detail["reply_topics"] = reply.topics
            question.detail["reply_question"] = clarification
            question.detail["reply_handoff"] = handoff
            question.save(update_fields=["detail"])
    if reply.detail["author"] != "asesor":
        return
    request = earlier.filter(kind="solicitud_humana", detail__completed__isnull=True).first()
    if request and end >= request.occurred_at:
        record_wait(reply, request, end, "espera_humana", None)
        previous = request
        advisor = request.detail.get("responsible")
        assignments = earlier.filter(
            kind="asignacion", occurred_at__gte=request.occurred_at
        )
        for change in assignments:
            kind = "espera_asesor" if advisor else "espera_sin_asignar"
            record_wait(reply, previous, change.occurred_at, kind, advisor, change.occurred_at.isoformat())
            advisor = change.detail["responsible"]
            previous = change
        record_wait(
            reply, previous, end, "espera_asesor" if advisor else "espera_sin_asignar", advisor,
        )
        request.detail["completed"] = True
        request.save(update_fields=["detail"])


def project_replies():
    candidates = ConversationFact.objects.filter(
        kind="mensaje", classified_at__isnull=False,
        detail__author__in=["maia", "asesor"],
    ).filter(detail__reply_projected__isnull=True, detail__reply_skipped__isnull=True)
    candidates = candidates.order_by("occurred_at", "message_id")
    candidates = candidates.exclude(
        channel="whatsapp", message_id__in=WhatsAppDelivery.objects.filter(
            status__in=["queued", "sending", "uncertain"]
        ).values("message_id").exclude(message_id=None)
    )
    for reply in candidates[:BATCH]:
        with transaction.atomic():
            reply = ConversationFact.objects.select_for_update().get(pk=reply.pk)
            message = Message.objects.select_related("conversation").filter(pk=reply.message_id).first()
            if not message:
                reply.detail["reply_skipped"] = True
                reply.save(update_fields=["detail"])
                continue
            end = message.created_at
            if message.is_error or message.display_kind == "hidden":
                reply.detail["reply_skipped"] = True
            elif reply.channel == "whatsapp":
                delivery = WhatsAppDelivery.objects.filter(message_id=message.pk).order_by(
                    "-created_at"
                ).first()
                if delivery and delivery.status in {"queued", "sending", "uncertain"}:
                    continue
                if not delivery or delivery.status not in {"sent", "delivered", "read"} or not delivery.sent_at:
                    reply.detail["reply_skipped"] = True
                else:
                    end = delivery.sent_at
            if not reply.detail.get("reply_skipped"):
                resolve_waits(reply, message, end)
                reply.detail["reply_projected"] = True
            reply.save(update_fields=["detail"])
