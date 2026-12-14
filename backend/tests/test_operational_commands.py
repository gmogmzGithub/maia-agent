"""Operator-facing maintenance and command outcomes, with provider I/O isolated."""

import json
from datetime import timedelta
from io import StringIO

import httpx
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from datalayer.capture_catalog import CONTRACT_VERSION
from datalayer.captures import accept
from datalayer.models import AccountThrottle, Property, User
from tests.test_capture import approved  # noqa: F401
from tests.test_capture import owner as owner
from worker import tasks

pytestmark = pytest.mark.django_db(transaction=True)


def test_demo_command_is_idempotent_and_never_creates_accounts():
    out = StringIO()
    call_command("seed_demo", stdout=out)
    call_command("seed_demo", stdout=out)
    assert Property.objects.count() == 4
    assert not User.objects.exists()
    assert all(p.title.startswith("PRUEBA") for p in Property.objects.all())


def test_configuration_and_contract_exports_are_read_only():
    out = StringIO()
    call_command("capture_mail_status", stdout=out)
    assert json.loads(out.getvalue())["delivery_counts"] == {}
    out = StringIO()
    call_command("export_openapi", stdout=out)
    schema = json.loads(out.getvalue())
    assert "/api/conversations" in schema["paths"]
    assert not Property.objects.exists()


@pytest.mark.parametrize(
    "response,expected",
    [
        ({"ok": True, "result": []}, "Sin chats privados"),
        (
            {"ok": True, "result": [{"message": {"chat": {"id": 1, "type": "group"}}}]},
            "Sin chats privados",
        ),
        (
            {
                "ok": True,
                "result": [
                    {"message": {"chat": {"id": 2, "type": "private", "username": "asesora"}}},
                    {"message": {"chat": {"id": 3, "type": "private", "first_name": "Nombre"}}},
                    {"message": {"chat": {"id": 4, "type": "private"}}},
                ],
            },
            "Asesor: 4",
        ),
        ({"ok": False}, "Telegram rechazó"),
    ],
)
def test_private_chat_discovery_never_prints_token_or_message(
    settings, monkeypatch, response, expected
):
    from datalayer.management.commands import telegram_private_chats as command

    settings.TELEGRAM_BOT_TOKEN = "test-token-never-print"
    client = httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=response))
    )
    monkeypatch.setattr(command.httpx, "Client", lambda **kwargs: client)
    out = StringIO()
    if response["ok"]:
        call_command("telegram_private_chats", stdout=out)
        assert expected in out.getvalue()
    else:
        with pytest.raises(CommandError, match=expected):
            call_command("telegram_private_chats", stdout=out)
    assert settings.TELEGRAM_BOT_TOKEN not in out.getvalue()


def test_chat_discovery_requires_configuration_and_sanitizes_transport_errors(
    settings, monkeypatch
):
    from datalayer.management.commands import telegram_private_chats as command

    settings.TELEGRAM_BOT_TOKEN = ""
    with pytest.raises(CommandError, match="Configura"):
        call_command("telegram_private_chats")
    settings.TELEGRAM_BOT_TOKEN = "test-secret"

    def fail(request):
        raise httpx.ConnectError("private token must not escape")

    client = httpx.Client(transport=httpx.MockTransport(fail))
    monkeypatch.setattr(command.httpx, "Client", lambda **kwargs: client)
    with pytest.raises(CommandError, match=r"\(ConnectError\)") as error:
        call_command("telegram_private_chats")
    assert "private token" not in str(error.value)


def test_capture_maintenance_expires_agreement_and_reclaims_old_throttles(owner):
    capture, _ = approved(owner)
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    capture.agreements.update(expires_at=timezone.now() - timedelta(seconds=1))
    AccountThrottle.objects.create(
        key="test-expired", started_at=timezone.now() - timedelta(days=2)
    )
    tasks.maintain_captures(0)
    capture.refresh_from_db()
    assert capture.status == "expired"
    assert not AccountThrottle.objects.filter(key="test-expired").exists()
    assert capture.events.filter(action="expired").count() == 1
    tasks.maintain_captures(0)
    assert capture.events.filter(action="expired").count() == 1


def test_registered_delivery_task_records_local_email_without_external_channel(owner):
    from datalayer.deliveries import delivery

    row = delivery(
        "email", "test:operator-delivery", owner.email, "Correo de prueba", "Texto de prueba"
    )
    tasks.deliver_capture_message(row.pk)
    row.refresh_from_db()
    assert row.status == "sent" and row.provider == "django" and row.attempts == 1
    tasks.deliver_capture_message(row.pk)
    row.refresh_from_db()
    assert row.attempts == 1
