"""Visibility and expiration of conversational content."""

import calendar
from datetime import UTC

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone


def _shift_year(stamp, years):
    stamp = stamp.astimezone(UTC)
    year = stamp.year + years
    return stamp.replace(year=year, day=min(stamp.day, calendar.monthrange(year, stamp.month)[1]))


def expires_at(occurred_at):
    return _shift_year(occurred_at, 1)


def message_is_current(occurred_at, now=None):
    return expires_at(occurred_at) > (now or timezone.now())


def expired_timestamps(field, now=None):
    cutoff = _shift_year(now or timezone.now(), -1)
    expired = Q(**{f"{field}__lte": cutoff})
    if cutoff.month == 2 and cutoff.day == 28 and calendar.isleap(cutoff.year):
        leap_day = cutoff.replace(day=29, hour=0, minute=0, second=0, microsecond=0)
        expired |= Q(**{f"{field}__gte": leap_day, f"{field}__lte": cutoff.replace(day=29)})
    return expired


def unexpired(query, now=None):
    return query.exclude(expired_timestamps("created_at", now))


def live_facts(query=None, now=None):
    from datalayer.models import ConversationFact

    rows = ConversationFact.objects.all() if query is None else query
    return rows.filter(expires_at__gt=now or timezone.now())


def archived_facts(query=None, now=None):
    return live_facts(query, now).filter(kind="mensaje", archived_at__isnull=False)


def _require_storage():
    if not settings.CONVERSATION_ARCHIVE_BUCKET:
        raise ValueError("Configura el bucket y habilita la caducidad antes de continuar.")


def expire_pending(batch=500, *, now=None):
    from datalayer.conversation_archive import ConversationArchive
    from datalayer.conversation_metrics import compact_fact
    from datalayer.models import (
        ConversationFact,
        Execution,
        Message,
        Notification,
        WhatsAppDelivery,
        WhatsAppEvent,
    )

    if not settings.CONVERSATION_RETENTION_ENABLED:
        return 0
    _require_storage()
    now = now or timezone.now()
    due = ConversationFact.objects.filter(expires_at__lte=now, classified_at__isnull=False).filter(
        Q(conversation_id__isnull=True) | Q(detail__journey_projected=True)
    )
    keys = list(due.order_by("expires_at", "pk").values_list("pk", flat=True)[:batch])
    archive = None
    for key in keys:
        with transaction.atomic():
            fact = due.select_for_update().filter(pk=key).first()
            if not fact:
                continue
            if fact.message_id:
                if archive is None:
                    archive = ConversationArchive()
                archive.delete(fact)
                Message.objects.filter(pk=fact.message_id).update(
                    text="", properties=[], presentation=None, continuity=None, public_sources={}
                )
                WhatsAppDelivery.objects.filter(message_id=fact.message_id).update(payload={})
            compact_fact(fact)
            fact.delete()

    WhatsAppEvent.objects.filter(expired_timestamps("received_at", now)).exclude(
        payload={}
    ).update(payload={})
    old_content = expired_timestamps("created_at", now)
    Notification.objects.filter(old_content).exclude(summary="", payload={}).update(summary="", payload={})
    Execution.objects.filter(old_content).exclude(tool_events=[]).update(tool_events=[])
    return len(keys)


def apply_restored_retention(batch=500):
    from datalayer.conversation_history import import_history
    from datalayer.conversation_projection import project_pending
    from datalayer.models import ConversationFact

    if not settings.CONVERSATION_RETENTION_ENABLED:
        raise ValueError("Configura el bucket y habilita la caducidad antes de continuar.")
    _require_storage()
    while import_history(batch):
        pass
    while project_pending(batch):
        pass
    now = timezone.now()
    while expire_pending(batch, now=now):
        pass
    if ConversationFact.objects.filter(expires_at__lte=now).exists():
        raise RuntimeError("Quedan hechos de conversación vencidos pendientes de procesar.")
