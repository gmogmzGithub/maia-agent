"""Idle turns and provider clients retain their lifecycle guarantees."""

import asyncio
from datetime import timedelta

import httpx
import pytest
from django.utils import timezone

from datalayer.deliveries import delivery
from datalayer.models import Conversation, Execution, Message
from datalayer.turns import pending_turn_delay
from harness.runtime import attend
from tests.test_capture import owner as owner
from tests.test_capture_mail import resend_settings as resend_settings  # noqa: F401
from tests.test_increment import close_async_connections as close_async_connections  # noqa: F401
from worker.capture_delivery import deliver

pytestmark = pytest.mark.django_db(transaction=True)


def test_idle_turn_does_not_start_execution_or_contact_model():
    conversation = Conversation.objects.create()
    asyncio.run(attend(conversation.pk))
    assert not Execution.objects.exists()
    assert not conversation.messages.exists()


def test_pending_message_waits_for_quiet_then_skips_already_answered_revision():
    conversation = Conversation.objects.create(pending_since=timezone.now())
    Message.objects.create(conversation=conversation, role="user", text="Hola")
    delay = asyncio.run(pending_turn_delay(conversation.pk))
    assert 0 < delay <= 3
    asyncio.run(attend(conversation.pk))
    assert asyncio.run(pending_turn_delay(conversation.pk)) <= 0
    assert not Execution.objects.exists()


def test_pending_delay_respects_ceiling_and_requires_pending_turn():
    conversation = Conversation.objects.create()
    Message.objects.create(conversation=conversation, role="user", text="Hola")
    assert asyncio.run(pending_turn_delay(conversation.pk)) == 0
    conversation.pending_since = timezone.now() - timedelta(seconds=11)
    conversation.save()
    assert asyncio.run(pending_turn_delay(conversation.pk)) < 0


def test_resend_closes_only_the_client_it_creates(owner, resend_settings, monkeypatch):
    owned = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"id": "owned"}))
    )
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: owned)
    row = delivery("email", "owned-client", owner.email, "Aviso", "Texto")
    deliver(row.pk)
    row.refresh_from_db()
    assert row.status == "sent" and row.provider_id == "owned"
    assert owned.is_closed


def test_resend_keeps_supplied_client_reusable(owner, resend_settings):
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"id": "shared"}))
    ) as client:
        for event in ("first", "second"):
            row = delivery("email", event, owner.email, "Aviso", "Texto")
            deliver(row.pk, client)
            row.refresh_from_db()
            assert row.status == "sent"
            assert not client.is_closed
