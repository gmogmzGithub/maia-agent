import uuid
from datetime import timedelta

import httpx
import pytest
from django.core.exceptions import ValidationError
from django.db import connection

from datalayer.followups import eligible, ensure_cycle, set_permission, template_options
from datalayer.models import (
    Conversation,
    Message,
    WhatsAppDelivery,
    WhatsAppEvent,
)
from tests.test_followups import attempt  # noqa: F401
from tests.test_followups import setup as setup
from worker import tasks, whatsapp

pytestmark = pytest.mark.django_db(transaction=True)


def test_new_intention_requires_a_new_user_interaction_after_previous_cycle(setup):
    conv, cycle, template, now = setup
    with pytest.raises(ValidationError, match="todavía"):
        ensure_cycle(conv, new=True)
    cycle.closed_at = now - timedelta(minutes=1)
    cycle.save()
    with pytest.raises(ValidationError, match="interacción"):
        ensure_cycle(conv, new=True)
    Message.objects.create(conversation=conv, role="user", text="Quiero comenzar otra búsqueda.")
    new = ensure_cycle(conv, new=True)
    assert new.pk != cycle.pk and new.intent_id != cycle.intent_id


def test_expired_unclosed_cycle_is_closed_when_new_interaction_starts_intention(setup):
    conv, cycle, template, now = setup
    cycle.started_at = now - timedelta(days=100)
    cycle.save()
    Message.objects.create(conversation=conv, role="user", text="Nueva búsqueda con datos actuales")
    new = ensure_cycle(conv, new=True)
    cycle.refresh_from_db()
    assert cycle.closed_at and new.pk != cycle.pk


def test_permission_without_prospect_does_not_create_a_cycle():
    conv = Conversation.objects.create(browser_id=uuid.uuid4())
    set_permission(conv, True)
    conv.refresh_from_db()
    assert conv.followup_permission and not conv.prospect_id


@pytest.mark.parametrize(
    "state,expected",
    [("paused", "paused"), ("no_permission", "permission_required"), ("suspended", "suspended")],
)
def test_followup_eligibility_preserves_each_independent_pause(setup, state, expected):
    conv, cycle, template, now = setup
    if state == "paused":
        conv.automation_paused = True
        conv.save()
    elif state == "no_permission":
        cycle.permission = False
        cycle.save()
    else:
        cycle.suspended = True
        cycle.reason = ""
        cycle.save()
    assert eligible(cycle, now) == expected


@pytest.mark.parametrize(
    "body,fields",
    [
        ("Sin variables", []),
        ("Dato {{2}}", ["kind"]),
        ("Dato {{1}}", ["unknown"]),
        ("Dato {{1}}", ["neighborhood"]),
        (" ".join(["texto"] * 46) + " {{1}}", ["kind"]),
        ("Primero {{1}} — segundo", ["kind"]),
        ("¿Uno {{1}}? ¿Dos?", ["kind"]),
    ],
)
def test_template_choices_reject_unsupported_fields_or_unapproved_structure(setup, body, fields):
    conv, cycle, template, now = setup
    template.body = body
    template.fields = fields
    template.save()
    assert template_options(cycle) == []


def test_recovery_preserves_uncertain_sends_and_restores_queued_work_without_recreating_it(setup):
    conv, cycle, template, now = setup
    message = Message.objects.create(conversation=conv, role="assistant", text="Mensaje")
    sending = WhatsAppDelivery.objects.create(
        conversation=conv,
        message=message,
        recipient=conv.prospect.phone,
        event_key="recovery:old",
        payload={"type": "template"},
        status="sending",
        sent_at=now - timedelta(minutes=3),
    )
    tracked = attempt(cycle, day=1)
    tracked.delivery = sending
    tracked.status = "prepared"
    tracked.save()
    queued = WhatsAppDelivery.objects.create(
        conversation=conv,
        message=message,
        recipient=conv.prospect.phone,
        event_key="recovery:queued",
        payload={"type": "template"},
        status="queued",
    )
    tracked2 = attempt(cycle, day=5)
    tracked2.delivery = queued
    tracked2.save()
    WhatsAppDelivery.objects.create(
        conversation=conv,
        message=message,
        recipient=conv.prospect.phone,
        event_key="recovery:direct",
        payload={"type": "template"},
        status="queued",
    )
    WhatsAppEvent.objects.create(key="queued-provider-event", payload={})
    whatsapp.recover()
    sending.refresh_from_db()
    tracked.refresh_from_db()
    assert sending.status == "uncertain" and tracked.status == "uncertain"
    with connection.cursor() as cursor:
        cursor.execute("SELECT task_name FROM procrastinate_jobs")
        names = {row[0] for row in cursor.fetchall()}
    assert {"process_followup", "send_whatsapp", "process_whatsapp_event"} <= names
    tasks.send_whatsapp(str(sending.pk))
    sending.refresh_from_db()
    assert sending.status == "uncertain"
    tasks.maintain_followups(0)
    assert WhatsAppDelivery.objects.count() == 3


@pytest.mark.parametrize(
    "state,expected",
    [
        ("outside_window", "skipped"),
        ("unconfigured", "blocked"),
        ("empty_receipt", "uncertain"),
        ("large_receipt", "uncertain"),
    ],
)
def test_whatsapp_delivery_does_not_invent_receipts_or_bypass_configuration(
    setup, settings, state, expected
):
    conv, cycle, template, now = setup
    conv.last_whatsapp_at = now - timedelta(hours=25)
    conv.save()
    message = Message.objects.create(conversation=conv, role="assistant", text="Texto de prueba")
    row = WhatsAppDelivery.objects.create(
        conversation=conv,
        message=message,
        recipient=conv.prospect.phone,
        event_key="test:receipt",
        payload={"type": "text" if state == "outside_window" else "template"},
        status="queued",
    )
    if state == "unconfigured":
        settings.WHATSAPP_ACCESS_TOKEN = ""
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200, json={"messages": [{"id": "x" * 257 if state == "large_receipt" else ""}]}
            )
        )
    ) as client:
        whatsapp.deliver(row.pk, client)
    row.refresh_from_db()
    assert row.status == expected
