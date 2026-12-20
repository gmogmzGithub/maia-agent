import uuid
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from datalayer.capture_catalog import CONTRACT_VERSION
from datalayer.captures import accept
from datalayer.crm_attention import attention
from datalayer.models import (
    Appointment,
    CalendarAuthorization,
    Capture,
    Conversation,
    EasyBrokerConnection,
    EasyBrokerListing,
    Message,
    User,
    WhatsAppDelivery,
)
from tests.test_appointments import setup as setup  # noqa: F401
from tests.test_capture import approved
from tests.test_capture import owner as owner  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_attention_is_staff_only(owner):
    client = Client()
    assert client.get("/api/crm/attention").status_code in {401, 403}
    client.force_login(owner)
    assert client.get("/api/crm/attention").status_code in {401, 403}
    owner.is_staff = True
    owner.save()
    result = client.get("/api/crm/attention")
    assert result.status_code == 200
    assert all(result.json()[key] == [] for key in ["inventory", "captures", "prospects", "advisors", "appointments", "easybroker"])
    assert "credentials" not in result.content.decode()


def test_each_whatsapp_delivery_retains_its_own_operational_pending():
    staff = User.objects.create_user("staff-delivery@example.test", is_staff=True)
    conversation = Conversation.objects.create(browser_id=uuid.uuid4(), channel="whatsapp")
    first, second = [
        WhatsAppDelivery.objects.create(
            conversation=conversation,
            message=Message.objects.create(conversation=conversation, role="assistant", text=status),
            event_key=f"review-{status}", recipient="525500000001", status=status,
        )
        for status in ("uncertain", "failed")
    ]
    client = Client()
    client.force_login(staff)
    payload = client.get("/api/crm/attention").json()
    cases = [item for item in payload["pending"] if item["action"] == "whatsapp"]
    assert {item["delivery_id"] for item in cases} == {str(first.pk), str(second.pk)}
    assert {item["href"] for item in cases} == {
        f"/crm?conversation={conversation.pk}&message={delivery.message_id}" for delivery in (first, second)
    }
    assert payload["prospects"] == [str(conversation.pk)]
    second.status = "sent"
    second.save(update_fields=["status"])
    cases_after = [item for item in client.get("/api/crm/attention").json()["pending"] if item["action"] == "whatsapp"]
    assert cases_after == [next(item for item in cases if item["delivery_id"] == str(first.pk))]


def test_capture_attention_checks_publishability_and_deduplicates(owner):
    capture, staff = approved(owner)
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    assert attention(staff, "session")["inventory"] == [capture.property_id]
    capture.assets.all().delete()
    assert attention(staff, "session")["inventory"] == []
    Capture.objects.filter(pk=capture.pk).update(status="submitted", pending_request={"kind": "change"})
    Capture.objects.create(owner=owner, status="draft", pending_request={"kind": "change"})
    assert attention(staff, "session")["captures"] == [str(capture.pk)]


def test_conversations_and_calendar_authorization_are_session_scoped(setup):
    conversation, _, connection, _ = setup
    actor = User.objects.create_user("staff@example.test", is_staff=True)
    conversation.human_requested = True
    conversation.save()
    anonymous = Conversation.objects.create(browser_id=uuid.uuid4(), human_requested=True)
    fields = dict(advisor=connection.advisor, actor=actor, session_hash="session", state_hash="state", verifier="", candidate="private-test-token")
    CalendarAuthorization.objects.create(**fields)
    expired = CalendarAuthorization.objects.create(**fields)
    CalendarAuthorization.objects.filter(pk=expired.pk).update(created_at=timezone.now()-timedelta(minutes=11))
    CalendarAuthorization.objects.create(**{**fields, "session_hash": "other-session"})
    result = attention(actor, "session")
    assert set(result["prospects"]) == {str(conversation.pk), str(anonymous.pk)}
    assert result["prospect_ids"] == [conversation.prospect_id]
    assert result["advisors"] == [connection.advisor_id]


def test_visit_attention_and_connection_warnings_have_separate_counts(setup):
    conversation, prop, connection, start = setup
    actor = User.objects.create_user("staff@example.test", is_staff=True)
    fields = dict(conversation=conversation, prospect=conversation.prospect, property=prop,
                  advisor=connection.advisor, connection=connection, connection_generation=connection.generation,
                  start=start, end=start+timedelta(hours=1))
    past = timezone.now()-timedelta(days=1)
    review = Appointment.objects.create(**{**fields, "start": past, "end": past+timedelta(hours=1)}, status="review")
    overdue = Appointment.objects.create(**{**fields, "start": past, "end": past+timedelta(hours=1)}, status="confirmed")
    Appointment.objects.create(**fields, status="confirmed")
    Appointment.objects.create(**fields, status="cancelled")
    broker = EasyBrokerConnection.objects.create(name="Test", advisor=connection.advisor, encrypted_key="private", key_fingerprint="fingerprint", error_code="expired")
    listing = EasyBrokerListing.objects.create(connection=broker, public_id="TEST-1", status="published")
    value = attention(actor, "session")
    assert set(value["appointments"]) == {str(review.pk), str(overdue.pk)}
    assert value["easybroker"] == [str(listing.pk)]
    assert value["connection_warnings"] == 1
