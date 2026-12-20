import uuid
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.db import connection as database
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from datalayer.appointments import (
    date_time,
    google_free,
    slots,
    submit,
    validate_windows,
    visit_time,
)
from datalayer.booking_tools import ProposalConflict, confirm_visit_proposal, visit_tool
from datalayer.errors import Superseded
from datalayer.models import AppointmentProposal, Conversation, User
from tests.test_appointments import Calendar, reserve  # noqa: F401
from tests.test_appointments import setup as setup
from tests.test_http_workflows import send
from worker.google_calendar import CalendarError

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "windows",
    [
        None,
        [{}] * 29,
        [{}],
        [{"day": 0, "start": "11:00", "end": "10:00"}],
        [{"day": 7, "start": "10:00", "end": "11:00"}],
        [{"day": 0, "start": "not-time", "end": "11:00"}],
    ],
)
def test_booking_windows_are_structured_bounded_and_ordered(windows):
    with pytest.raises(ValidationError):
        validate_windows(windows)


@pytest.mark.parametrize("value", [None, "invalid", {}, 5])
def test_booking_datetime_rejects_ambiguous_values(value):
    with pytest.raises(ValidationError):
        date_time(value)


def test_visit_summary_includes_year_for_other_years(setup):
    start = setup[3].replace(year=2020)
    assert "2020" in visit_time(start)


def test_google_occupancy_can_exclude_only_our_own_verified_event(setup):
    from types import SimpleNamespace

    start = setup[3]
    end = start + timedelta(hours=1)
    cal = Calendar()
    cal.occupied = [{"start": start.isoformat(), "end": end.isoformat()}]
    assert google_free(cal, start, end, existing=SimpleNamespace(start=start, end=end)) is True
    assert google_free(cal, start, end) is False
    cal.occupied = [
        {
            "start": (end + timedelta(hours=1)).isoformat(),
            "end": (end + timedelta(hours=2)).isoformat(),
        }
    ]
    assert google_free(cal, start, end) is True


def test_slot_lookup_reports_horizon_and_provider_failure_to_advisor(setup):
    conv, prop, conn, start = setup
    future = (timezone.localtime() + timedelta(days=200)).date().isoformat()
    assert slots(conv, prop.pk, future, calendar=Calendar())["pending"] is True

    class Unavailable(Calendar):
        def busy(self, *args):
            raise CalendarError("test_unavailable")

    result = slots(conv, prop.pk, calendar=Unavailable())
    assert result["pending"] is True


@pytest.mark.parametrize(
    "case", ["missing_contact", "unverified", "advisor_changed", "duration_changed"]
)
def test_booking_commands_revalidate_identity_advisor_and_duration(setup, case):
    conv, prop, conn, start = setup
    params = {}
    if case == "missing_contact":
        conv.declared_phone = ""
        conv.save()
    if case == "unverified":
        conv.phone_verified_at = None
        conv.save()
    if case == "advisor_changed":
        params["expected_advisor"] = 999999
    if case == "duration_changed":
        params["expected_end"] = start + timedelta(minutes=5)
    with pytest.raises(ValidationError):
        submit(conv, prop, start, request_id=uuid.uuid4(), **params)


@pytest.mark.parametrize(
    "case",
    [
        "different_action",
        "different_conversation",
        "pending_change",
        "not_confirmed",
        "accept_without_staff",
    ],
)
def test_existing_booking_cannot_be_reused_or_changed_without_valid_state(setup, case):
    conv, prop, conn, start = setup
    visit = submit(conv, prop, start, request_id=uuid.uuid4())
    operation = visit.operations.get()
    if case == "different_action":
        with pytest.raises(ValidationError):
            submit(conv, prop, start, request_id=operation.request_id, action="cancel")
    elif case == "different_conversation":
        other = Conversation.objects.create(
            browser_id=uuid.uuid4(),
            prospect=conv.prospect,
            declared_phone=conv.declared_phone,
            verified_phone=conv.verified_phone,
            phone_verified_at=timezone.now(),
        )
        with pytest.raises(ValidationError):
            submit(other, prop, start, request_id=uuid.uuid4(), appointment=visit, action="cancel")
    else:
        if case != "pending_change":
            operation.status = "succeeded"
            operation.save()
        with pytest.raises(ValidationError):
            submit(
                conv,
                prop,
                start,
                request_id=uuid.uuid4(),
                appointment=visit,
                action="accept" if case == "accept_without_staff" else "cancel",
            )


def test_booking_tool_respects_current_revision_contact_and_action(setup):
    conv, prop, conn, start = setup
    with pytest.raises(Superseded):
        visit_tool(conv.pk, conv.revision + 1, "prepare_visit", {})
    assert visit_tool(conv.pk, conv.revision, "unknown", {}) == {"error": "unknown_tool"}
    assert visit_tool(conv.pk, conv.revision, "prepare_visit", {"action": "invalid"}) == {
        "error": "invalid_action"
    }
    conv.phone_verified_at = None
    conv.save()
    assert visit_tool(conv.pk, conv.revision, "prepare_visit", {})["error"] == "contact_required"


def test_proposal_confirmation_is_explicit_and_blocked_when_team_controls_conversation(setup):
    conv, prop, conn, start = setup
    proposal = AppointmentProposal.objects.create(
        conversation=conv,
        property=prop,
        advisor=conn.advisor,
        start=start,
        end=start + timedelta(hours=1),
    )
    with pytest.raises(ProposalConflict):
        confirm_visit_proposal(conv, proposal.pk, False)
    conv.automation_paused = True
    conv.save()
    with pytest.raises(ProposalConflict, match="control"):
        confirm_visit_proposal(conv, proposal.pk)


def test_proposal_confirmation_locks_reservation_and_conversation_once(setup):
    conv, prop, conn, start = setup
    proposal = AppointmentProposal.objects.create(
        conversation=conv,
        property=prop,
        advisor=conn.advisor,
        start=start,
        end=start + timedelta(hours=1),
    )
    with CaptureQueriesContext(database) as queries:
        appointment = confirm_visit_proposal(conv, proposal.pk)

    locked = [query["sql"] for query in queries if "FOR UPDATE" in query["sql"]]
    assert sum('FROM "core_bookingpolicy"' in sql for sql in locked) == 1
    assert sum('FROM "core_conversation"' in sql for sql in locked) == 1
    assert confirm_visit_proposal(conv, proposal.pk).pk == appointment.pk


def test_staff_http_booking_rules_and_outcomes(setup):
    conv, prop, conn, start = setup
    user = User.objects.create_user("booking-admin@example.test", is_staff=True, is_superuser=True)
    client = Client()
    client.force_login(user)
    assert (
        send(
            client, "PUT", "/api/crm/booking-policy", {"notice_hours": 0, "horizon_days": 30}
        ).status_code
        == 200
    )
    assert (
        send(
            client,
            "PUT",
            f"/api/crm/properties/{prop.pk}/visits",
            {
                "duration": 60,
                "windows": [{"day": start.weekday(), "start": "09:00", "end": "18:00"}],
            },
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/crm/appointments/options",
            {"conversation_id": str(conv.pk), "property_id": prop.pk, "offset": 101},
        ).status_code
        == 422
    )
    value = {
        "conversation_id": str(conv.pk),
        "property_id": prop.pk,
        "start": start.isoformat(),
        "request_id": str(uuid.uuid4()),
        "confirmed": False,
    }
    assert send(client, "POST", "/api/crm/appointments", value).status_code == 422
    visit, cal = reserve(setup)
    path = f"/api/crm/appointments/{visit.pk}/change"
    assert (
        send(
            client,
            "POST",
            path,
            {"action": "cancel", "confirmed": False, "request_id": str(uuid.uuid4())},
        ).status_code
        == 422
    )
    assert (
        send(
            client,
            "POST",
            path,
            {"action": "unknown", "confirmed": True, "request_id": str(uuid.uuid4())},
        ).status_code
        == 422
    )
    assert (
        send(
            client,
            "POST",
            path,
            {"action": "done", "confirmed": True, "request_id": str(uuid.uuid4())},
        ).status_code
        == 409
    )
    visit.start = timezone.now() - timedelta(hours=2)
    visit.end = timezone.now() - timedelta(hours=1)
    visit.save()
    assert (
        send(
            client,
            "POST",
            path,
            {"action": "done", "confirmed": True, "request_id": str(uuid.uuid4())},
        ).json()["status"]
        == "done"
    )
    assert client.get(f"/api/crm/properties/{prop.pk}/participants").status_code == 200
