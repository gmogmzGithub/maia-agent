"""Transactional attempts and durable outcomes of appointment operations."""

import hashlib
import uuid
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from datalayer.appointments import (
    booking_policy,
    conflicts,
    notify_appointment,
    reconcile_prospect,
    validate_slot,
    visit_time,
)
from datalayer.models import Appointment, AppointmentOperation, ProspectEvent

IN_PROGRESS = ("queued", "running", "verifying")
BLOCKS_APPOINTMENT_CHANGES = (*IN_PROGRESS, "review")
STALE_AFTER = timedelta(seconds=50)


class LocalSlotConflict(Exception):
    pass


@transaction.atomic
def claim(operation_id, *, job_is_current):
    op = (
        AppointmentOperation.objects.select_for_update()
        .select_related(
            "appointment__connection",
            "appointment__property",
            "appointment__advisor",
            "appointment__prospect",
            "appointment__conversation",
        )
        .get(pk=operation_id)
    )
    if op.status not in IN_PROGRESS or not job_is_current():
        return None
    if op.status == "running" and op.updated_at > timezone.now() - STALE_AFTER:
        return None
    if op.status == "verifying" and op.verify_after and op.verify_after > timezone.now():
        return None
    op.status = "running"
    op.attempts += 1
    op.save(update_fields=["status", "attempts", "updated_at"])
    return op


def _current_attempt(op):
    return (
        AppointmentOperation.objects.select_for_update(of=("self",))
        .select_related("appointment__connection")
        .filter(pk=op.pk, attempts=op.attempts, status="running")
        .first()
    )


@transaction.atomic
def finish(op, observation=None, *, cancelled=False):
    booking_policy(lock=True)
    op = _current_attempt(op)
    if op is None:
        return
    a = op.appointment
    if not a.connection.connected or a.connection.generation != a.connection_generation:
        review(op, "calendar_connection_changed", observation)
        return
    if cancelled:
        a.status = "cancelled"
    else:
        a.status, a.start, a.end = "confirmed", op.start, op.end
        a.google_id, a.etag = op.google_id, observation["etag"]
    a.observed, a.checked_at = observation or {}, timezone.now()
    a.save()
    op.status, op.error_code = "completed", ""
    op.save(update_fields=["status", "error_code", "updated_at"])
    from datalayer.conversation_analytics import appointment_fact

    if cancelled or op.action != "move":
        appointment_fact(op, "visita_cancelada" if cancelled else "visita_confirmada")
    a.operations.filter(status="review").exclude(pk=op.pk).update(status="resolved")
    reconcile_prospect(a.prospect_id, op.actor)
    headline = (
        "Visita cancelada"
        if cancelled
        else ("Visita reprogramada" if op.action == "move" else "Visita confirmada")
    )
    summary = f"{headline}: {a.property.title}, {visit_time(a.start, a.end)}"
    notify_appointment(a, str(op.pk), summary, headline=headline)
    ProspectEvent.objects.create(prospect=a.prospect, actor=op.actor, description=summary)


@transaction.atomic
def review(op, code, observation=None):
    op = _current_attempt(op)
    if op is None:
        return
    op.status, op.error_code = "review", code
    op.save(update_fields=["status", "error_code", "updated_at"])
    a = op.appointment
    a.status = "review"
    if observation is not None:
        a.observed = observation
    a.save(update_fields=["status", "observed", "updated_at"])
    notify_appointment(a, "review:" + str(op.pk), "Cita requiere revisión: " + code)


@transaction.atomic
def failed(op, code):
    op = _current_attempt(op)
    if op is None:
        return
    op.status, op.error_code = "failed", code
    op.save(update_fields=["status", "error_code", "updated_at"])
    if op.action == "create":
        op.appointment.status = "failed"
        op.appointment.save(update_fields=["status", "updated_at"])
    notify_appointment(
        op.appointment, "failed:" + str(op.pk), "Solicitud de cita sin confirmar: " + code
    )


@transaction.atomic
def verify_later(op, code, *, recovering):
    op = _current_attempt(op)
    if op is None:
        return
    if (recovering and op.error_code == "worker_interrupted") or op.attempts >= 6:
        review(op, "verification_required")
        return
    op.status, op.error_code = "verifying", code
    op.verify_after = timezone.now() + timedelta(minutes=1)
    op.save(update_fields=["status", "error_code", "verify_after", "updated_at"])


@transaction.atomic
def accept_external_slot(op, start, end):
    """Save the observed slot if this attempt still owns it and the slot is free."""
    policy = booking_policy(lock=True)
    if _current_attempt(op) is None:
        return False
    a = op.appointment
    validate_slot(a.property, start, end, policy, duration=a.duration)
    if conflicts(
        a.property,
        a.advisor,
        a.connection,
        a.prospect_id,
        start,
        end,
        exclude=a.pk,
        exclude_operation=op.pk,
        exclude_appointment_operations=a.pk,
    ):
        raise LocalSlotConflict
    op.start, op.end = start, end
    op.save(update_fields=["start", "end", "updated_at"])
    return True


@transaction.atomic
def mark_sent(op):
    """Commit the mutation marker before the adapter can issue a Calendar write."""
    locked = _current_attempt(op)
    if locked is None or locked.sent_at:
        return False
    locked.sent_at = timezone.now()
    locked.google_id = op.google_id
    locked.save(update_fields=["sent_at", "google_id", "updated_at"])
    op.sent_at = locked.sent_at
    return True


@transaction.atomic
def apply_inspection(inspected, observation, *, observed_times=None):
    booking_policy(lock=True)
    appointment = (
        Appointment.objects.select_for_update(of=("self",))
        .select_related("connection")
        .get(pk=inspected.pk)
    )
    if (
        appointment.status != "confirmed"
        or appointment.etag != inspected.etag
        or appointment.google_id != inspected.google_id
        or appointment.connection_id != inspected.connection_id
        or appointment.connection_generation != inspected.connection_generation
        or appointment.connection.generation != inspected.connection.generation
        or appointment.operations.filter(status__in=BLOCKS_APPOINTMENT_CHANGES).exists()
    ):
        return
    appointment.checked_at = timezone.now()
    if observation.get("etag") == appointment.etag and observation.get("status") != "cancelled":
        appointment.save(update_fields=["checked_at"])
        return

    appointment.status, appointment.observed = "review", observation
    appointment.save(update_fields=["status", "observed", "checked_at", "updated_at"])
    start, end = observed_times or (appointment.start, appointment.end)
    AppointmentOperation.objects.create(
        appointment=appointment,
        request_id=uuid.uuid4(),
        action="external",
        status="review",
        start=start,
        end=end,
        google_id=appointment.google_id,
        error_code="external_change",
    )
    version = hashlib.sha256(str(observation.get("etag", "missing")).encode()).hexdigest()[:16]
    notify_appointment(
        appointment, f"external:{appointment.pk}:{version}", "Cambio externo detectado. Revisa la cita en el CRM."
    )


def recover_interrupted(operation_id, *, retire_job):
    """Retire the job and reclaim the operation in the caller's queue transaction."""
    op = (
        AppointmentOperation.objects.select_for_update()
        .filter(pk=operation_id, status__in=IN_PROGRESS)
        .first()
    )
    retire_job()
    if op is None:
        return None
    if op.status == "running":
        op.status = "verifying" if op.sent_at else "queued"
        op.error_code = "worker_interrupted"
        op.verify_after = None
        op.save(update_fields=["status", "error_code", "verify_after", "updated_at"])
    return op.pk


def stale_operation_ids(now):
    return AppointmentOperation.objects.filter(
        status__in=IN_PROGRESS, updated_at__lt=now - STALE_AFTER
    ).values_list("pk", flat=True)
