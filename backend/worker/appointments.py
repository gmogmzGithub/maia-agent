"""Durable calendar operations and reconciliation, without open SQL/network transactions."""

import hashlib
from datetime import timedelta
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from datalayer import appointment_operations as operations
from datalayer.appointments import (
    booking_policy,
    date_time,
    google_free,
    notify_appointment,
    validate_slot,
)
from datalayer.models import Appointment, AppointmentOperation
from worker.dispatch import running_job
from worker.google_calendar import CalendarError, GoogleCalendar


def projection(event):
    return {
        key: event.get(key)
        for key in (
            "id",
            "etag",
            "status",
            "summary",
            "location",
            "start",
            "end",
            "extendedProperties",
        )
    }


def event_times(event):
    return date_time(event["start"]["dateTime"]), date_time(event["end"]["dateTime"])


def event_matches(event, operation):
    try:
        return (
            event.get("status") != "cancelled"
            and event_times(event) == (operation.start, operation.end)
            and event.get("extendedProperties", {}).get("private", {}).get("maia_operation")
            == str(operation.pk)
        )
    except (KeyError, ValidationError):
        return False


def body_for(operation):
    a = operation.appointment
    return {
        "summary": "Maia · " + a.property.title,
        "location": a.property.public_address,
        "description": "Visita coordinada por Maia. " + str(a.pk),
        "start": {"dateTime": operation.start.isoformat(), "timeZone": "America/Mexico_City"},
        "end": {"dateTime": operation.end.isoformat(), "timeZone": "America/Mexico_City"},
        "transparency": "opaque",
        "extendedProperties": {
            "private": {"maia_appointment": str(a.pk), "maia_operation": str(operation.pk)}
        },
    }


def process(operation_id, calendar=None, *, job_id=None):
    op = operations.claim(operation_id, job_is_current=lambda: running_job(job_id))
    if op is None:
        return
    a = op.appointment
    calendar = calendar or GoogleCalendar(a.connection)
    recovering = bool(op.sent_at)
    try:
        if a.connection_generation != a.connection.generation or not a.connection.connected:
            raise CalendarError("calendar_disconnected")
        current = None
        if op.action != "create" or recovering:
            try:
                current = calendar.event(op.google_id)
            except CalendarError as exc:
                if exc.status not in {404, 410}:
                    raise
                # Missing is not success. Do not release a hold on an ambiguous 404.
                if recovering and not (exc.status == 410 and op.action == "cancel"):
                    raise CalendarError("event_result_unknown") from None
                current = {"status": "cancelled"} if exc.status == 410 else {"missing": True}
                if current.get("missing") and op.action != "restore":
                    operations.review(op, "event_missing_requires_review", projection(current))
                    return
        if recovering:
            if current and op.action == "cancel" and current.get("status") == "cancelled":
                operations.finish(op, projection(current), cancelled=True)
            elif current and event_matches(current, op):
                operations.finish(op, projection(current))
            else:
                raise CalendarError("event_result_unknown")
            return
        if op.action == "accept":
            if current.get("status") == "cancelled":
                operations.finish(op, projection(current), cancelled=True)
                return
            start, end = event_times(current)
            if not google_free(
                calendar, start, end, existing=SimpleNamespace(start=start, end=end)
            ):
                raise CalendarError("calendar_slot_unavailable")
            if not operations.accept_external_slot(op, start, end):
                return
            operations.finish(op, projection(current))
            return
        if op.action != "create" and op.action != "restore":
            if current.get("status") == "cancelled" or current.get("etag") != a.etag:
                operations.review(op, "external_change", projection(current))
                return
        if op.action != "cancel":
            validate_slot(a.property, op.start, op.end, booking_policy(), duration=a.duration)
            occupied_event = None
            if current and current.get("status") != "cancelled" and not current.get("missing"):
                occupied_start, occupied_end = event_times(current)
                occupied_event = SimpleNamespace(start=occupied_start, end=occupied_end)
            if not google_free(
                calendar,
                op.start,
                op.end,
                existing=occupied_event,
            ):
                raise CalendarError("calendar_slot_unavailable")
        if op.action == "restore" and current.get("status") == "cancelled":
            # A deliberate restoration is a new business operation, not a retry.
            op.google_id = op.pk.hex
            current = None
        elif op.action == "restore" and current.get("missing"):
            # Reuse the original ID after an ambiguous 404. A delayed original
            # creation cannot become a second event under another identifier.
            current = None
        if not operations.mark_sent(op):
            return
        if op.action == "cancel":
            calendar.delete(op.google_id, current["etag"])
            operations.finish(op, cancelled=True)
        else:
            body = body_for(op)
            if op.action == "create" or current is None:
                result = calendar.create({"id": op.google_id, **body})
            else:
                result = calendar.change(op.google_id, body, current["etag"])
            if not event_matches(result, op) or not result.get("etag"):
                raise CalendarError("event_result_unknown")
            operations.finish(op, projection(result))
    except CalendarError as exc:
        if exc.code in {
            "calendar_disconnected",
            "calendar_connection_changed",
            "calendar_key_unavailable",
        }:
            operations.review(op, exc.code)
        elif exc.status == 412 and not recovering:
            operations.review(op, "external_change")
        elif recovering or (
            op.sent_at and (exc.status == 409 or exc.status == 0 or exc.status >= 500)
        ):
            operations.verify_later(op, exc.code, recovering=recovering)
        else:
            operations.failed(op, exc.code)
    except operations.LocalSlotConflict:
        operations.failed(op, "local_conflict")
    except (ValidationError, KeyError, TypeError):
        if op.sent_at:
            operations.review(op, "invalid_google_result")
        else:
            operations.failed(op, "slot_rules_changed")


def inspect_appointment(appointment_id, calendar=None):
    a = Appointment.objects.select_related("connection", "property", "advisor", "prospect").get(
        pk=appointment_id
    )
    if (
        a.status != "confirmed"
        or a.operations.filter(status__in=operations.BLOCKS_APPOINTMENT_CHANGES).exists()
    ):
        return
    calendar = calendar or GoogleCalendar(a.connection)
    inspected_etag, inspected_id = a.etag, a.google_id
    try:
        event = calendar.event(a.google_id)
        if event.get("etag") == a.etag and event.get("status") != "cancelled":
            Appointment.objects.filter(pk=a.pk).update(checked_at=timezone.now())
            return
    except CalendarError as exc:
        if exc.status not in {404, 410} and exc.code != "calendar_disconnected":
            return
        event = {"unavailable": exc.code}
    with transaction.atomic():
        booking_policy(lock=True)
        a = Appointment.objects.select_for_update().get(pk=a.pk)
        if (
            a.status != "confirmed"
            or a.etag != inspected_etag
            or a.google_id != inspected_id
            or a.operations.filter(status__in=operations.BLOCKS_APPOINTMENT_CHANGES).exists()
        ):
            return
        a.status, a.observed, a.checked_at = (
            "review",
            projection(event) if "id" in event else event,
            timezone.now(),
        )
        a.save(update_fields=["status", "observed", "checked_at", "updated_at"])
        import uuid

        try:
            observed_start, observed_end = event_times(event)
            if observed_start >= observed_end:
                raise KeyError
        except (KeyError, TypeError, ValidationError):
            observed_start, observed_end = a.start, a.end
        AppointmentOperation.objects.create(
            appointment=a,
            request_id=uuid.uuid4(),
            action="external",
            status="review",
            start=observed_start,
            end=observed_end,
            google_id=a.google_id,
            error_code="external_change",
        )
        notify_appointment(
            a,
            "external:"
            + str(a.pk)
            + ":"
            + hashlib.sha256(str(event.get("etag", "missing")).encode()).hexdigest()[:16],
            "Cambio externo detectado. Revisa la cita en el CRM.",
        )


def maintain():
    from worker.dispatch import (
        enqueue_appointment,
        enqueue_inspection,
        interrupted_jobs,
        retire_job,
    )

    now = timezone.now()
    with transaction.atomic():
        for job in interrupted_jobs("process_appointment", now):
            operation_id = operations.recover_interrupted(
                job.args["operation_id"], retire_job=lambda: retire_job(job.pk)
            )
            if operation_id is not None:
                enqueue_appointment(operation_id)
        for operation_id in operations.stale_operation_ids(now):
            enqueue_appointment(operation_id)
        for a in Appointment.objects.filter(status="confirmed", end__gt=now):
            if a.checked_at is None or a.checked_at < now - timedelta(minutes=5):
                enqueue_inspection(a.pk)
