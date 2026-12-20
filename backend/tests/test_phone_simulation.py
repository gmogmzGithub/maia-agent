import io
import os
import re
import subprocess
import sys
import uuid
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from datalayer import phone_verification as proofs
from datalayer.models import Capture, CaptureDelivery, Conversation, PhoneVerification, User
from tests.test_increment import browser, post

pytestmark = pytest.mark.django_db(transaction=True)
PHONE = "+523312345678"


@pytest.fixture
def simulation(settings, monkeypatch):
    settings.DEBUG = True
    settings.PHONE_VERIFICATION_SIMULATED = True
    send = Mock(side_effect=AssertionError("Simulation must not call Meta"))
    monkeypatch.setattr("worker.phone_verification.send", send)
    return send


def test_simulation_preserves_digest_only_and_recovers_code(simulation):
    value = proofs.start("subject", PHONE, "owner", "ip")
    item = PhoneVerification.objects.get()
    assert value["simulated"] is True and value["status"] == "simulated"
    assert len(value["development_code"]) == 6
    assert item.digest == proofs.fingerprint(f"{item.pk}:{value['development_code']}")
    assert proofs.output(item)["development_code"] == value["development_code"]
    accept = Mock()
    proofs._confirm("subject", item.pk, value["development_code"], accept)
    accept.assert_called_once_with(PHONE, simulated=True)
    item.refresh_from_db()
    assert item.digest == "" and "development_code" not in proofs.output(item)
    simulation.assert_not_called()


def test_production_settings_refuse_simulation():
    result = subprocess.run(
        [sys.executable, "-c", "import maia.settings"],
        env={
            **os.environ,
            "DJANGO_DEBUG": "false",
            "PHONE_VERIFICATION_SIMULATED": "true",
            "DJANGO_SECRET_KEY": "test-only-secret-for-startup-validation",
        },
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "La verificación simulada de celular requiere DEBUG" in result.stderr


@pytest.mark.parametrize("setting", ["DEBUG", "PHONE_VERIFICATION_SIMULATED"])
def test_simulation_cannot_verify_or_expose_code_after_disabling(simulation, settings, setting):
    value = proofs.start("subject", PHONE, "owner", "ip")
    setattr(settings, setting, False)
    item = PhoneVerification.objects.get()
    assert "development_code" not in proofs.output(item)
    with pytest.raises(proofs.VerificationError):
        proofs._confirm("subject", item.pk, value["development_code"], Mock())
    user = User(
        phone=PHONE,
        verified_phone=PHONE,
        phone_verified_at=timezone.now(),
        phone_verification_simulated=True,
    )
    conversation = Conversation(
        declared_phone=PHONE,
        verified_phone=PHONE,
        phone_verified_at=timezone.now(),
        phone_verification_simulated=True,
    )
    assert not proofs.owner_verified(user) and not proofs.contact_verified(conversation)


def test_simulation_retains_expiry_attempts_and_resend_limits(simulation, monkeypatch):
    value = proofs.start("subject", PHONE, "owner", "ip")
    with pytest.raises(proofs.VerificationError) as error:
        proofs.start("subject", PHONE, "owner", "ip")
    assert error.value.status == 429
    wrong = "111111" if value["development_code"] != "111111" else "222222"
    for _ in range(5):
        with pytest.raises(proofs.VerificationError):
            proofs._confirm("subject", value["id"], wrong, Mock())
    with pytest.raises(proofs.VerificationError) as error:
        proofs._confirm("subject", value["id"], value["development_code"], Mock())
    assert error.value.status == 429


@pytest.mark.parametrize("microseconds", [-1, 0])
def test_verification_expiry_boundary_uses_server_time(simulation, monkeypatch, microseconds):
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    value = proofs.start("subject", PHONE, "owner", "ip")
    item = PhoneVerification.objects.get()
    now = item.expires_at + timedelta(microseconds=microseconds)
    accept = Mock()
    if microseconds < 0:
        proofs._confirm("subject", item.pk, value["development_code"], accept)
        accept.assert_called_once_with(PHONE, simulated=True)
    else:
        with pytest.raises(proofs.VerificationError, match="El código venció"):
            proofs._confirm("subject", item.pk, value["development_code"], accept)
        accept.assert_not_called()


@pytest.mark.parametrize("microseconds", [-1, 0])
def test_verification_resend_boundary_uses_server_time(simulation, monkeypatch, microseconds):
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    initial = proofs.start("subject", PHONE, "owner", "ip")
    now += timedelta(seconds=60, microseconds=microseconds)
    if microseconds < 0:
        with pytest.raises(proofs.VerificationError) as error:
            proofs.start("subject", PHONE, "owner", "ip")
        assert error.value.status == 429
    else:
        resent = proofs.start("subject", PHONE, "owner", "ip")
        assert initial["id"] != resent["id"]


def test_owner_registration_draft_email_phone_and_submission(simulation, settings, tmp_path):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.CAPTURE_EMAIL_PROVIDER = "django"
    settings.MEDIA_ROOT = tmp_path
    client, headers = browser()
    result = post(
        client,
        "/api/capture/account",
        {
            "action": "register",
            "email": "poc-owner@example.test",
            "phone": PHONE,
            "password": "some-long-safe-password",
        },
        headers,
    )
    assert result.status_code == 200
    headers = {"HTTP_X_CSRFTOKEN": result.json()["csrf_token"]}
    assert client.get("/api/capture/requests").status_code == 403
    user = User.objects.get(email="poc-owner@example.test")
    email = CaptureDelivery.objects.get(recipient=user.email)
    token = re.search(r"#verify=(\S+)", email.body).group(1)
    result = post(client, "/api/capture/account", {"action": "verify", "token": token}, headers)
    assert result.status_code == 200 and result.json()["account"]["verified"]
    data = {
        "name": "PRUEBA POC",
        "municipality": "Zapopan",
        "neighborhood": "Centro",
        "private_address": "PRUEBA Dirección 123",
        "title": "PRUEBA POC",
        "price": "123000",
        "latitude": 20.67,
        "longitude": -103.35,
        "phone_confirmed": True,
    }
    saved = post(
        client,
        "/api/capture/requests",
        {"id": str(uuid.uuid4()), "revision": 0, "data": data},
        headers,
    )
    assert saved.status_code == 200 and saved.json()["status"] == "draft"
    capture = saved.json()
    path = f"/api/capture/requests/{capture['id']}"
    for i in range(5):
        image = io.BytesIO()
        Image.new("RGB", (80, 60), color=(i * 20, 60, 70)).save(image, format="JPEG")
        uploaded = client.post(
            path + "/upload",
            data={
                "kind": "photo",
                "request_id": str(uuid.uuid4()),
                "revision": capture["revision"],
                "file": SimpleUploadedFile(
                    f"photo-{i}.jpg", image.getvalue(), content_type="image/jpeg"
                ),
            },
            **headers,
        )
        assert uploaded.status_code == 200, uploaded.content
        capture = uploaded.json()
    blocked = post(client, path, {"action": "submit", "revision": capture["revision"]}, headers)
    assert blocked.status_code == 422 and "Verifica tu celular" in blocked.json()["detail"]
    post(client, "/api/auth/logout", {}, headers)
    headers = {"HTTP_X_CSRFTOKEN": client.get("/api/session").json()["csrf_token"]}
    login = post(
        client,
        "/api/capture/account",
        {"action": "login", "email": user.email, "password": "some-long-safe-password"},
        headers,
    )
    assert login.status_code == 200
    headers = {"HTTP_X_CSRFTOKEN": login.json()["csrf_token"]}
    restored = client.get(path).json()
    assert restored["data"]["title"] == data["title"] and len(restored["assets"]) == 5
    start = post(
        client,
        "/api/phone-verification",
        {"action": "start", "purpose": "owner", "phone": PHONE},
        headers,
    )
    assert start.status_code == 200 and start.json()["simulated"]
    confirmed = post(
        client,
        "/api/phone-verification",
        {
            "action": "confirm",
            "purpose": "owner",
            "id": start.json()["id"],
            "code": start.json()["development_code"],
        },
        headers,
    )
    assert (
        confirmed.status_code == 200 and confirmed.json()["account"]["phone_verification_simulated"]
    )
    submitted = post(client, path, {"action": "submit", "revision": restored["revision"]}, headers)
    assert submitted.status_code == 200 and submitted.json()["status"] == "submitted"
    assert Capture.objects.get(pk=restored["id"]).assets.count() == 5
    simulation.assert_not_called()


@pytest.mark.parametrize("allowed", [False, True])
def test_prospect_simulation_is_marked_and_never_starts_real_followup(
    simulation, settings, allowed
):
    client, headers = browser()
    conversation = Conversation.objects.create(
        browser_id=client.session["browser_id"],
        human_requested=True,
        intent_started_at=timezone.now(),
    )
    post(client, f"/api/conversations/{conversation.pk}/contact/prepare", {"phone": PHONE}, headers)
    data = {"purpose": "contact", "conversation_id": str(conversation.pk), "phone": PHONE}
    value = post(client, "/api/phone-verification", {**data, "action": "start"}, headers).json()
    result = post(
        client,
        "/api/phone-verification",
        {
            **data,
            "action": "confirm",
            "id": value["id"],
            "code": value["development_code"],
            "whatsapp_followup": allowed,
        },
        headers,
    )
    assert result.status_code == 200
    assert result.json()["conversation"]["contact_verification_simulated"]
    assert result.json()["conversation"]["followup_permission"] is allowed
    from types import SimpleNamespace

    from datalayer.followups import eligible
    from datalayer.models import FollowupCycle

    assert not FollowupCycle.objects.exists()
    conversation.refresh_from_db()
    assert (
        eligible(
            SimpleNamespace(prospect=conversation.prospect, conversation=conversation),
            timezone.now(),
        )
        == "simulated_phone"
    )
    settings.PHONE_VERIFICATION_SIMULATED = False
    restored = client.get(f"/api/conversations/{conversation.pk}").json()
    assert restored["contact_registered"] is False
