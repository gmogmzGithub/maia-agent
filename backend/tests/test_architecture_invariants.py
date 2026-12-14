import uuid
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.test import Client
from django.utils import timezone

from datalayer.access import Access
from datalayer.capture_catalog import CONTRACT_VERSION
from datalayer.capture_events import record_change
from datalayer.captures import accept, output
from datalayer.crm_attention import attention
from datalayer.inventory import set_publication
from datalayer.models import Advisor, User
from datalayer.publication_authorization import authorize
from tests.test_appointments import setup as setup  # noqa: F401
from tests.test_capture import approved
from tests.test_capture import owner as owner  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "state,ready,waiting",
    [
        ("manual", True, False),
        ("cancelled", True, False),
        ("queued", False, True),
        ("photos", False, False),
        ("expired", False, False),
        ("request", False, False),
        ("blocked", True, False),
    ],
)
def test_one_capture_decision_drives_inbox_inventory_and_capture(owner, state, ready, waiting):
    capture, staff = approved(owner)
    if state in {"cancelled", "queued", "blocked"}:
        authorize(capture, staff, True)
        capture.save()
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    if state == "cancelled":
        set_publication(capture.property_id, True)
        set_publication(capture.property_id, False)
    elif state == "photos":
        capture.assets.all().delete()
    elif state == "expired":
        capture.agreements.update(expires_at=timezone.now() - timedelta(seconds=1))
    elif state == "request":
        capture.pending_request = {"kind": "withdraw"}
        capture.save()
    elif state == "blocked":
        capture.publication_authorization = {
            **capture.publication_authorization,
            "state": "blocked",
            "reason": "Revisión requerida",
        }
        capture.save()
    capture.refresh_from_db()
    result = attention(staff, "test")
    work = output(capture, staff=True)["work"]
    tasks = [task for task in result["pending"] if task["action"] == "publish"]
    assert work["publication"]["ready"] is ready
    assert (capture.property_id in result["inventory"]) is ready
    assert bool(tasks) is not waiting
    assert (str(capture.pk) in result["captures"]) is not waiting
    assert work["tab"] == ("process" if waiting else "review")
    if tasks:
        assert tasks[0]["reason"] == work["publication"]["reason"]
        assert tasks[0]["ready"] is ready


def test_recording_history_does_not_withdraw_and_rolls_back_notices(owner):
    capture, staff = approved(owner)
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    set_publication(capture.property_id, True)
    capture.refresh_from_db()
    before = capture.deliveries.count()
    with pytest.raises(RuntimeError), transaction.atomic():
        record_change(capture, staff, "future_change", "PRIVATE")
        raise RuntimeError("rollback")
    assert capture.deliveries.count() == before
    record_change(capture, staff, "withdraw", "Only an event, not a command")
    capture.property.refresh_from_db()
    assert capture.property.published and capture.property.withdrawn_at is None


def test_http_and_internal_policy_agree_and_unknown_capabilities_stay_denied(owner):
    capture, staff = approved(owner)
    user = User.objects.create_user(
        "advisor-policy@example.test", is_staff=True, crm_role="advisor"
    )
    advisor = Advisor.objects.create(name="Other", user=user)
    access = Access(user)
    assert not access.owns(capture, "capture")
    with pytest.raises(PermissionDenied):
        access.require_record(capture, "capture")
    with pytest.raises(PermissionDenied):
        access.require_closing_creation(None)
    client = Client()
    client.force_login(user)
    assert client.get(f"/api/crm/captures/{capture.pk}").status_code == 403
    assert client.get("/api/crm/unknown-future-route").status_code == 403
    capture.advisor = advisor
    capture.save()
    assert Access(user).owns(capture, "capture")
    assert client.get(f"/api/crm/captures/{capture.pk}").status_code == 200
    with pytest.raises(PermissionDenied):
        Access(user).require_assignment(staff.pk + 1000)
    assert (
        client.post(
            "/api/crm/closings",
            data={"request_id": str(uuid.uuid4())},
            content_type="application/json",
        ).status_code
        == 403
    )


def test_original_appointment_advisor_keeps_command_permission_after_reassignment(setup):
    from datalayer.appointments import submit
    from datalayer.models import Appointment

    conversation, prop, connection, start = setup
    user = User.objects.create_user(
        "original-visit@example.test", is_staff=True, crm_role="advisor"
    )
    advisor = connection.advisor
    advisor.user = user
    advisor.save()
    visit = Appointment.objects.create(
        conversation=conversation,
        prospect=conversation.prospect,
        property=prop,
        advisor=advisor,
        connection=connection,
        connection_generation=connection.generation,
        start=start,
        end=start + timedelta(hours=1),
        status="confirmed",
    )
    other = Advisor.objects.create(name="Reassigned")
    prop.advisor = other
    prop.save()
    conversation.prospect.advisor = other
    conversation.prospect.save()
    assert Access(user).owns(visit, "appointment")
    assert (
        submit(
            conversation,
            prop,
            start,
            request_id=uuid.uuid4(),
            action="cancel",
            appointment=visit,
            actor=user,
        ).pk
        == visit.pk
    )


def test_internal_closing_commands_reject_unrelated_buyer(owner):
    from datalayer import closings
    from datalayer.models import Prospect
    from tests.test_closings import confirm, facts

    capture, _ = approved(owner)
    user = User.objects.create_user(
        "closing-policy@example.test", is_staff=True, crm_role="advisor"
    )
    advisor = capture.advisor
    advisor.user = user
    advisor.save()
    team = (user, user, advisor)
    data = facts(team, operation=capture.property.operation)
    row = closings.create_draft(
        user, request_id=uuid.uuid4(), data=data, origin="current", offer_id=capture.property_id
    )
    foreign = Prospect.objects.create(
        phone="+523311112222", advisor=Advisor.objects.create(name="Foreign")
    )
    changed = {**data, "buyer_id": foreign.pk}
    with pytest.raises(PermissionDenied):
        closings.update_draft(user, row["id"], revision=row["revision"], data=changed)
    row = confirm(team, row)
    with pytest.raises(PermissionDenied):
        closings.command(
            user,
            row["id"],
            action="correct",
            request_id=uuid.uuid4(),
            revision=row["revision"],
            data=changed,
            reason="Correction",
        )


def test_renewal_and_notice_incident_share_capture_review_projection(owner):
    capture, staff = approved(owner)
    capture.status = "expired"
    capture.save()
    capture.deliveries.filter(channel="email").update(status="failed")
    work = output(capture, staff=True)["work"]
    result = attention(staff, "test")
    assert work["tab"] == "review"
    assert str(capture.pk) in result["captures"]
    assert {"renew", "notification"} <= {item["action"] for item in result["pending"]}
