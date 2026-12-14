import uuid
from datetime import timedelta

import pytest
from django.db import transaction

from datalayer.models import Message, WhatsAppDelivery, WhatsAppEvent
from datalayer.whatsapp import apply_status, process_event, store_events
from tests.test_followups import payload  # noqa: F401
from tests.test_followups import setup as setup

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("message", [None, {}, {"id": 5}, {"id": "x" * 257}])
def test_malformed_provider_messages_are_not_queued(setup, message):
    store_events(
        payload(message=message if message is not None else {"id": "valid"})
        if message is not None
        else {"entry": [{"id": "other-account"}]}
    )
    assert not WhatsAppEvent.objects.exists()


@pytest.mark.parametrize(
    "change", ["invalid_token", "wrong_number", "conflicting_id", "unknown_id"]
)
def test_whatsapp_receipts_are_bound_to_known_recipient_and_provider_id(setup, change):
    conv, cycle, template, now = setup
    message = Message.objects.create(conversation=conv, role="assistant", text="Prueba")
    row = WhatsAppDelivery.objects.create(
        conversation=conv,
        message=message,
        event_key="callback-test",
        recipient="523312345678",
        provider_id="known-id",
        status="sent",
        payload={},
    )
    item = {
        "id": "known-id",
        "status": "delivered",
        "recipient_id": "523312345678",
        "biz_opaque_callback_data": str(row.pk),
    }
    if change == "invalid_token":
        item["id"] = "missing"
        item["biz_opaque_callback_data"] = "invalid"
    if change == "wrong_number":
        item["recipient_id"] = "523312345679"
    if change == "conflicting_id":
        item["id"] = "other-id"
    if change == "unknown_id":
        item["id"] = "missing"
        item["biz_opaque_callback_data"] = str(uuid.uuid4())
    with transaction.atomic():
        apply_status(item)
    row.refresh_from_db()
    assert row.status == "sent"


@pytest.mark.parametrize("kind", ["audio", "image"])
def test_nontext_whatsapp_input_is_recorded_without_inventing_transcription(setup, kind):
    conv, cycle, template, now = setup
    data = {
        "from": "523312345678",
        "id": "new-" + kind,
        "timestamp": str(int(now.timestamp())),
        "type": kind,
    }
    store_events(payload(message=data))
    event = WhatsAppEvent.objects.get()
    process_event(event.pk)
    event.refresh_from_db()
    assert event.status == "processed"
    assert Message.objects.filter(role="user", text__contains="recibido").exists()
    assert WhatsAppDelivery.objects.filter(event_key=f"unsupported:{event.pk}").exists()


@pytest.mark.parametrize("change", ["invalid_sender", "future_timestamp"])
def test_whatsapp_invalid_sender_or_future_event_is_reviewable(setup, change):
    conv, cycle, template, now = setup
    data = {
        "from": "invalid" if change == "invalid_sender" else "523312345678",
        "id": "invalid-provider-event",
        "timestamp": str(
            int((now + timedelta(hours=1) if change == "future_timestamp" else now).timestamp())
        ),
        "type": "text",
        "text": {"body": "Hola"},
    }
    store_events(payload(message=data))
    event = WhatsAppEvent.objects.get()
    process_event(event.pk)
    event.refresh_from_db()
    assert event.status == "review" and event.error_code
