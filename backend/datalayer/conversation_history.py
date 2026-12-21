"""Restartable import from durable records with enough evidence for BI."""

from django.db import transaction
from django.db.models import Q

from datalayer.conversation_analytics import (
    appointment_fact,
    capture_fact,
    closing_fact,
    property_fact,
    register_message,
)
from datalayer.models import (
    AppointmentOperation,
    CaptureEvent,
    ClosingRevision,
    ConversationImportCursor,
    Message,
    PropertyEvent,
)


def import_appointment(operation):
    if operation.action == "create":
        appointment_fact(operation, "visita_solicitada")
    if operation.status == "completed" and operation.action != "move":
        appointment_fact(
            operation,
            "visita_cancelada" if operation.action == "cancel" else "visita_confirmada",
        )


def sources():
    return [
        (Message.objects.select_related("conversation__prospect"),
         lambda message: register_message(message, historical=True)),
        (CaptureEvent.objects.select_related("capture"), capture_fact),
        (ClosingRevision.objects.select_related("actor"), closing_fact),
        (PropertyEvent.objects.select_related("actor"), property_fact),
        (AppointmentOperation.objects.select_related("actor", "appointment__conversation__prospect"),
         import_appointment),
    ]


@transaction.atomic
def import_source(query, record, batch):
    cursor, _ = ConversationImportCursor.objects.select_for_update().get_or_create(
        source=query.model._meta.model_name
    )
    if cursor.last_at is not None:
        query = query.filter(
            Q(created_at__gt=cursor.last_at)
            | Q(created_at=cursor.last_at, pk__gt=cursor.last_id)
        )
    rows = list(query.order_by("created_at", "pk")[:batch])
    for row in rows:
        record(row)
    if rows:
        cursor.last_at, cursor.last_id = rows[-1].created_at, str(rows[-1].pk)
        cursor.save(update_fields=["last_at", "last_id"])
    return len(rows)


def import_history(batch=500):
    return sum(import_source(query, record, batch) for query, record in sources())
