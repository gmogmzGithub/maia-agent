import uuid
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from datalayer.appointments import submit
from datalayer.models import AppointmentOperation
from tests.test_appointments import Calendar, reserve  # noqa: F401
from tests.test_appointments import setup as setup
from worker.appointments import inspect_appointment, maintain, process
from worker.google_calendar import CalendarError

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("status", ["running", "verifying"])
def test_recent_or_scheduled_operation_is_not_started_again(setup, status):
    conv, prop, conn, start = setup
    visit = submit(conv, prop, start, request_id=uuid.uuid4())
    op = visit.operations.get()
    op.status = status
    op.verify_after = timezone.now() + timedelta(minutes=2)
    op.save()
    cal = Calendar()
    process(op.pk, cal)
    op.refresh_from_db()
    assert op.attempts == 0 and not cal.inserts
    inspect_appointment(visit.pk, cal)
    visit.refresh_from_db()
    assert visit.status == "pending"


@pytest.mark.parametrize("failure", ["missing", "malformed", "unavailable", "invalid_times"])
def test_external_calendar_inspection_preserves_or_reviews_without_cancelling(setup, failure):
    visit, cal = reserve(setup)
    original = cal.events[visit.google_id]
    if failure == "missing":
        cal.events = {}
    elif failure == "malformed":
        cal.events[visit.google_id] = {
            "id": visit.google_id,
            "etag": "changed",
            "start": {},
            "end": {},
        }
    elif failure == "invalid_times":
        cal.events[visit.google_id] = {**original, "etag": "changed", "end": original["start"]}
    else:

        class Unavailable(Calendar):
            def event(self, key):
                raise CalendarError("google_http_500", 500)

        cal = Unavailable()
    inspect_appointment(visit.pk, cal)
    visit.refresh_from_db()
    assert visit.status == ("confirmed" if failure == "unavailable" else "review")
    assert cal.deletes == 0


@pytest.mark.parametrize(
    "failure", ["invalid_rules", "malformed_result", "uncertain_result", "exhausted"]
)
def test_calendar_creation_distinguishes_rejected_rules_from_unknown_provider_result(
    setup, failure
):
    conv, prop, conn, start = setup
    visit = submit(conv, prop, start, request_id=uuid.uuid4())
    op = visit.operations.get()

    class Provider(Calendar):
        def create(self, body):
            if failure == "malformed_result":
                return {"start": {}, "end": {}}
            if failure == "uncertain_result":
                return {**super().create(body), "etag": ""}
            return super().create(body)

    cal = Provider()
    if failure == "invalid_rules":
        prop.published = False
        prop.save()
    if failure == "exhausted":
        op.sent_at = timezone.now() - timedelta(minutes=10)
        op.attempts = 5
        op.save()
    process(op.pk, cal)
    op.refresh_from_db()
    visit.refresh_from_db()
    assert (
        op.status
        == {
            "invalid_rules": "failed",
            "malformed_result": "verifying",
            "uncertain_result": "verifying",
            "exhausted": "review",
        }[failure]
    )
    assert not cal.deletes


def test_missing_existing_event_requires_review_before_cancellation(setup):
    conv, prop, conn, start = setup
    visit, cal = reserve(setup)
    cal.events = {}
    submit(conv, prop, start, request_id=uuid.uuid4(), action="cancel", appointment=visit)
    op = visit.operations.get(action="cancel")
    process(op.pk, cal)
    visit.refresh_from_db()
    assert visit.status == "review" and not cal.deletes


def test_provider_precondition_failure_keeps_local_hold_for_review(setup):
    conv, prop, conn, start = setup
    visit, cal = reserve(setup)

    class Rejected(Calendar):
        def delete(self, *args):
            raise CalendarError("google_http_412", 412)

    provider = Rejected()
    provider.events = cal.events
    submit(conv, prop, start, request_id=uuid.uuid4(), action="cancel", appointment=visit)
    process(visit.operations.get(action="cancel").pk, provider)
    visit.refresh_from_db()
    assert visit.status == "review"


def test_calendar_maintenance_enqueues_stale_operations_and_checks_future_visits(setup):
    conv, prop, conn, start = setup
    visit, cal = reserve(setup)
    visit.checked_at = timezone.now() - timedelta(minutes=10)
    visit.save()
    op = submit(
        conv, prop, start, request_id=uuid.uuid4(), action="cancel", appointment=visit
    ).operations.get(action="cancel")
    AppointmentOperation.objects.filter(pk=op.pk).update(
        updated_at=timezone.now() - timedelta(minutes=2)
    )
    maintain()
    with connection.cursor() as cursor:
        cursor.execute("SELECT task_name FROM procrastinate_jobs")
        names = [row[0] for row in cursor.fetchall()]
    assert "process_appointment" in names and "inspect_appointment" in names
