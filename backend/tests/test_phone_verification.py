import json
import uuid
from datetime import timedelta
from unittest.mock import Mock

import httpx
import pytest
from django.db import connection
from django.test import Client
from django.utils import timezone

from datalayer import phone_verification as proofs
from datalayer.models import CaptureDelivery, Conversation, PhoneVerification, Prospect, User
from tests.test_increment import browser, post
from worker import phone_verification as transport

pytestmark = pytest.mark.django_db(transaction=True)
PHONE = "+523312345678"
OTHER = "+523312345679"


@pytest.fixture
def codes(monkeypatch):
    sent = []
    monkeypatch.setattr(transport, "configured", lambda: True)

    def send(phone, code):
        assert not connection.in_atomic_block
        sent.append((phone, code))
        return "sent"

    monkeypatch.setattr(transport, "send", send)
    return sent


@pytest.fixture
def clock(monkeypatch):
    current = [timezone.now()]
    monkeypatch.setattr(timezone, "now", lambda: current[0])
    return current


def test_only_digest_persists_and_code_is_single_use(codes):
    result = proofs.start("subject", PHONE, "owner", "ip")
    row = PhoneVerification.objects.get()
    code = codes[0][1]
    assert len(code) == 6 and code.isdigit()
    assert row.digest and row.digest != code and code not in json.dumps(result)
    accepted = Mock()
    with pytest.raises(proofs.VerificationError):
        proofs._confirm("another-session", row.pk, code, accepted)
    proofs._confirm("subject", row.pk, code, accepted)
    accepted.assert_called_once_with(PHONE, simulated=False)
    row.refresh_from_db()
    assert row.consumed_at and row.digest == ""
    with pytest.raises(proofs.VerificationError):
        proofs._confirm("subject", row.pk, code, accepted)


def test_expiry_and_resend_revoke_previous_code(codes, clock):
    first = proofs.start("subject", PHONE, "owner", "ip")
    with pytest.raises(proofs.VerificationError) as error:
        proofs.start("subject", PHONE, "owner", "ip")
    assert error.value.status == 429
    clock[0] += timedelta(seconds=61)
    second = proofs.start("subject", PHONE, "owner", "ip")
    with pytest.raises(proofs.VerificationError):
        proofs._confirm("subject", first["id"], codes[0][1], Mock())
    clock[0] += timedelta(minutes=5)
    with pytest.raises(proofs.VerificationError):
        proofs._confirm("subject", second["id"], codes[1][1], Mock())


def test_failures_survive_errors_resend_and_sessions(codes, clock):
    first = proofs.start("subject", PHONE, "owner", "ip")
    wrong = "111111" if codes[0][1] != "111111" else "222222"
    for _ in range(4):
        with pytest.raises(proofs.VerificationError):
            proofs._confirm("subject", first["id"], wrong, Mock())
    clock[0] += timedelta(seconds=61)
    second = proofs.start("subject", PHONE, "owner", "ip")
    wrong = "111111" if codes[1][1] != "111111" else "222222"
    with pytest.raises(proofs.VerificationError):
        proofs._confirm("subject", second["id"], wrong, Mock())
    with pytest.raises(proofs.VerificationError) as error:
        proofs._confirm("subject", second["id"], codes[1][1], Mock())
    assert error.value.status == 429
    with pytest.raises(proofs.VerificationError) as error:
        proofs.start("other-session", PHONE, "contact", "other-ip")
    assert error.value.status == 429
    clock[0] += timedelta(minutes=15, seconds=1)
    assert proofs.start("subject", PHONE, "owner", "ip")["status"] == "sent"


def test_rolling_hour_and_day_limits_cross_session(codes, clock):
    for i in range(5):
        proofs.start(str(i), PHONE, "contact", str(i))
        clock[0] += timedelta(seconds=61)
    with pytest.raises(proofs.VerificationError) as error:
        proofs.start("new", PHONE, "owner", "new")
    assert error.value.status == 429
    clock[0] += timedelta(hours=1)
    for i in range(5):
        proofs.start(str(i), PHONE, "contact", str(i))
        clock[0] += timedelta(seconds=61)
    clock[0] += timedelta(hours=1)
    with pytest.raises(proofs.VerificationError) as error:
        proofs.start("new", PHONE, "owner", "new")
    assert error.value.status == 429


def test_request_limits_also_cover_subject(codes):
    proofs.start("subject", PHONE, "owner", "ip")
    with pytest.raises(proofs.VerificationError) as error:
        proofs.start(
            "subject",
            OTHER,
            "owner",
            "other",
        )
    assert error.value.status == 429


def test_unavailable_provider_creates_no_challenge(monkeypatch):
    monkeypatch.setattr(transport, "configured", lambda: False)
    with pytest.raises(proofs.VerificationError) as error:
        proofs.start("subject", PHONE, "owner", "ip")
    assert error.value.status == 503 and not PhoneVerification.objects.exists()


@pytest.mark.parametrize("status", ["failed", "uncertain"])
def test_delivery_outcomes_do_not_verify_or_retry(codes, monkeypatch, status):
    send = Mock(return_value=status)
    monkeypatch.setattr(transport, "send", send)
    result = proofs.start("subject", PHONE, "owner", "ip")
    assert result["status"] == status
    send.assert_called_once()
    assert PhoneVerification.objects.get().consumed_at is None


def test_transport_uses_authentication_body_and_copy_button(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "test"
    settings.WHATSAPP_PHONE_NUMBER_ID = "test-sender"
    settings.WHATSAPP_API_VERSION = "v23.0"
    settings.WHATSAPP_AUTH_TEMPLATE = "test_authentication"
    settings.WHATSAPP_AUTH_LANGUAGE = "es_MX"
    seen = []

    def handler(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"messages": [{"id": "accepted"}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert transport.send(PHONE, "123456", client=client) == "sent"
    assert seen[0]["template"]["name"] == "test_authentication"
    assert seen[0]["to"] == PHONE.lstrip("+")
    assert seen[0]["template"]["components"][1] == {
        "type": "button",
        "sub_type": "url",
        "index": "0",
        "parameters": [{"type": "text", "text": "123456"}],
    }


def owner_client():
    client, headers = browser()
    user = User.objects.create_user(
        "owner-proof@example.com",
        "some-long-safe-password",
        phone=PHONE,
        email_verified_at=timezone.now(),
    )
    client.force_login(user)
    # Login rotates the CSRF secret; retrieve its actual new value.
    headers = {"HTTP_X_CSRFTOKEN": client.get("/api/session").json()["csrf_token"]}
    return client, headers, user


def test_owner_verification_and_phone_change_require_password(codes, clock):
    client, headers, user = owner_client()
    path = "/api/phone-verification"
    first = post(client, path, {"purpose": "owner", "action": "start", "phone": PHONE}, headers)
    assert first.status_code == 200
    result = post(
        client,
        path,
        {"purpose": "owner", "action": "confirm", "id": first.json()["id"], "code": codes[0][1]},
        headers,
    )
    assert result.status_code == 200 and result.json()["account"]["phone_verified"]
    clock[0] += timedelta(seconds=61)
    assert (
        post(
            client, path, {"purpose": "owner", "action": "start", "phone": OTHER}, headers
        ).status_code
        == 403
    )
    changed = post(
        client,
        path,
        {
            "purpose": "owner",
            "action": "start",
            "phone": OTHER,
            "password": "some-long-safe-password",
        },
        headers,
    )
    assert changed.status_code == 200
    user.refresh_from_db()
    assert user.phone == PHONE
    result = post(
        client,
        path,
        {"purpose": "owner", "action": "confirm", "id": changed.json()["id"], "code": codes[1][1]},
        headers,
    )
    assert result.status_code == 200 and result.json()["account"]["phone"] == OTHER
    assert (
        CaptureDelivery.objects.filter(
            recipient=user.email, subject="Cambió tu celular en Maia"
        ).count()
        == 1
    )


def test_owner_challenge_cannot_cross_browser_or_password_change(codes):
    client, headers, user = owner_client()
    result = post(
        client,
        "/api/phone-verification",
        {"purpose": "owner", "action": "start", "phone": PHONE},
        headers,
    ).json()
    other, other_headers = browser()
    other.force_login(user)
    other_headers = {"HTTP_X_CSRFTOKEN": other.get("/api/session").json()["csrf_token"]}
    payload = {"purpose": "owner", "action": "confirm", "id": result["id"], "code": codes[0][1]}
    assert post(other, "/api/phone-verification", payload, other_headers).status_code == 422
    user.set_password("another-long-safe-password")
    user.save()
    assert post(client, "/api/phone-verification", payload, headers).status_code == 401


def test_contact_proof_registers_only_owned_session_without_followup_consent(codes):
    client, headers = browser()
    conversation = Conversation.objects.create(
        browser_id=client.session["browser_id"], human_requested=True
    )
    base = f"/api/conversations/{conversation.pk}/contact"
    assert post(client, base + "/prepare", {"phone": PHONE}, headers).status_code == 200
    assert (
        post(client, base + "/confirm", {"phone": PHONE, "confirmed": True}, headers).status_code
        == 422
    )
    data = {
        "purpose": "contact",
        "conversation_id": str(conversation.pk),
        "phone": PHONE,
        "action": "start",
    }
    result = post(client, "/api/phone-verification", data, headers)
    assert result.status_code == 200 and not Prospect.objects.exists()
    other, other_headers = browser()
    assert post(other, "/api/phone-verification", data, other_headers).status_code == 404
    confirmed = post(
        client,
        "/api/phone-verification",
        {**data, "action": "confirm", "id": result.json()["id"], "code": codes[0][1]},
        headers,
    )
    assert confirmed.status_code == 200 and confirmed.json()["conversation"]["contact_registered"]
    conversation.refresh_from_db()
    assert conversation.prospect_id and conversation.followup_permission is False
    assert not User.objects.exists()
    assert not conversation.messages.filter(text__contains=codes[0][1]).exists()


def test_owner_drafts_allowed_but_submission_requires_phone_proof():
    from datalayer.captures import save_draft, submit

    user = User.objects.create_user(
        "draft-proof@example.com", phone=PHONE, email_verified_at=timezone.now()
    )
    capture = save_draft(user, {}, uuid.uuid4(), 0)
    with pytest.raises(ValueError, match="Verifica tu celular"):
        submit(capture.pk, user, capture.revision)
    capture.refresh_from_db()
    assert capture.status == "draft"


def test_csrf_and_auth_required():
    client = Client(enforce_csrf_checks=True)
    assert (
        client.post(
            "/api/phone-verification",
            data=json.dumps({"purpose": "owner"}),
            content_type="application/json",
        ).status_code
        == 403
    )
    client, headers = browser()
    assert (
        post(
            client,
            "/api/phone-verification",
            {"purpose": "owner", "action": "start", "phone": PHONE},
            headers,
        ).status_code
        == 401
    )


def test_native_whatsapp_proof_cannot_authorize_website():
    native = Conversation(
        channel="whatsapp",
        whatsapp_sender=PHONE.lstrip("+"),
        declared_phone=PHONE,
        last_whatsapp_at=timezone.now(),
    )
    assert proofs.contact_verified(native)
    website = Conversation(channel="website", declared_phone=PHONE, last_whatsapp_at=timezone.now())
    assert not proofs.contact_verified(website)


def test_changing_candidate_away_and_back_revokes_code(codes):
    client, headers = browser()
    conversation = Conversation.objects.create(
        browser_id=client.session["browser_id"], human_requested=True
    )
    base = f"/api/conversations/{conversation.pk}/contact/prepare"
    post(client, base, {"phone": PHONE}, headers)
    data = {
        "purpose": "contact",
        "conversation_id": str(conversation.pk),
        "phone": PHONE,
        "action": "start",
    }
    first = post(client, "/api/phone-verification", data, headers).json()
    post(client, base, {"phone": OTHER}, headers)
    post(client, base, {"phone": PHONE}, headers)
    result = post(
        client,
        "/api/phone-verification",
        {**data, "action": "confirm", "id": first["id"], "code": codes[0][1]},
        headers,
    )
    assert result.status_code == 422
    assert not Prospect.objects.exists()


def test_status_recovers_pending_code_after_reload_without_sending(codes):
    client, headers, _ = owner_client()
    data = {"purpose": "owner", "phone": PHONE}
    first = post(client, "/api/phone-verification", {**data, "action": "start"}, headers).json()
    restored = post(client, "/api/phone-verification", {**data, "action": "status"}, headers)
    assert restored.status_code == 200 and restored.json()["id"] == first["id"]
    assert len(codes) == 1
    assert codes[0][1] not in restored.content.decode()


def test_concurrent_requests_to_same_phone_send_once(codes):
    from concurrent.futures import ThreadPoolExecutor

    from django.db import close_old_connections

    def attempt(subject):
        close_old_connections()
        try:
            return proofs.start(subject, PHONE, "contact", subject)["status"]
        except proofs.VerificationError as error:
            return error.status
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ["first", "second"]))
    assert results.count("sent") == 1 and results.count(429) == 1
    assert len(codes) == 1 and PhoneVerification.objects.count() == 1


def test_legacy_phone_does_not_authorize_booking():
    from django.core.exceptions import ValidationError

    from datalayer.appointments import submit
    from datalayer.models import Property

    prospect = Prospect.objects.create(phone=PHONE)
    conversation = Conversation.objects.create(
        browser_id=uuid.uuid4(), prospect=prospect, declared_phone=PHONE
    )
    prop = Property.objects.create(title="Test", price=100, operation="rent", kind="house")
    with pytest.raises(ValidationError, match="Verifica primero"):
        submit(conversation, prop, timezone.now() + timedelta(days=3), request_id=uuid.uuid4())


def test_ip_backstop_does_not_limit_every_visitor_to_one_request_per_minute(codes):
    proofs.start("first", PHONE, "owner", "shared-proxy")
    proofs.start("second", OTHER, "contact", "shared-proxy")
    assert len(codes) == 2


def test_owner_acceptance_rolls_back_evidence_notice_and_consumption(codes, monkeypatch):
    from datalayer import deliveries

    _, _, owner = owner_client()
    result = proofs.start(proofs.owner_subject(owner, "browser"), OTHER, "owner", "ip")
    original = deliveries.delivery

    def fail_after_notice(*args):
        original(*args)
        raise RuntimeError("notice persistence failed")

    monkeypatch.setattr(deliveries, "delivery", fail_after_notice)
    with pytest.raises(RuntimeError, match="notice persistence failed"):
        proofs.confirm_owner(owner, "browser", result["id"], codes[0][1])
    owner.refresh_from_db()
    item = PhoneVerification.objects.get(pk=result["id"])
    assert owner.phone == PHONE and not owner.phone_verified_at
    assert item.digest and item.consumed_at is None
    assert not CaptureDelivery.objects.exists()

    monkeypatch.setattr(deliveries, "delivery", original)
    proofs.confirm_owner(owner, "browser", item.pk, codes[0][1])
    owner.refresh_from_db()
    item.refresh_from_db()
    assert owner.phone == OTHER and proofs.owner_verified(owner)
    assert item.consumed_at and not item.digest
    assert CaptureDelivery.objects.count() == 1
    with pytest.raises(proofs.VerificationError):
        proofs.confirm_owner(owner, "browser", item.pk, codes[0][1])
    assert CaptureDelivery.objects.count() == 1


@pytest.mark.parametrize("changed", ["phone", "password"])
def test_owner_acceptance_rejects_stale_identity(codes, changed):
    _, _, owner = owner_client()
    result = proofs.start(proofs.owner_subject(owner, "browser"), PHONE, "owner", "ip")
    current = User.objects.get(pk=owner.pk)
    if changed == "phone":
        current.phone = OTHER
    else:
        current.set_password("another-long-safe-password")
    current.save()
    with pytest.raises(proofs.VerificationError):
        proofs.confirm_owner(owner, "browser", result["id"], codes[0][1])
    current.refresh_from_db()
    assert not current.phone_verified_at
    assert PhoneVerification.objects.get(pk=result["id"]).consumed_at is None


def test_contact_acceptance_rolls_back_registration_and_consumption(codes, monkeypatch):
    from datalayer import prospects
    from datalayer.schemas import ConfirmContactInput

    browser_key = str(uuid.uuid4())
    conversation = Conversation.objects.create(
        browser_id=browser_key, human_requested=True, contact_candidate={"phone": PHONE}
    )
    data = ConfirmContactInput(phone=PHONE, name="Prueba", confirmed=True, whatsapp_followup=False)
    result = proofs.start(proofs.contact_subject(conversation, browser_key), PHONE, "contact", "ip")
    original = prospects.confirm_contact

    def fail_after_registration(*args):
        original(*args)
        raise RuntimeError("registration failed")

    monkeypatch.setattr(prospects, "confirm_contact", fail_after_registration)
    with pytest.raises(RuntimeError, match="registration failed"):
        proofs.confirm_contact(conversation, browser_key, result["id"], codes[0][1], data)
    conversation.refresh_from_db()
    assert not conversation.phone_verified_at and not conversation.prospect_id
    assert not Prospect.objects.exists()
    assert PhoneVerification.objects.get(pk=result["id"]).consumed_at is None
    monkeypatch.setattr(prospects, "confirm_contact", original)
    proofs.confirm_contact(conversation, browser_key, result["id"], codes[0][1], data)
    conversation.refresh_from_db()
    assert conversation.prospect_id and proofs.contact_verified(conversation)
    assert PhoneVerification.objects.get(pk=result["id"]).consumed_at


def test_contact_acceptance_rejects_stale_candidate_version(codes):
    from datalayer.schemas import ConfirmContactInput

    browser_key = str(uuid.uuid4())
    conversation = Conversation.objects.create(
        browser_id=browser_key, human_requested=True, contact_candidate={"phone": PHONE}
    )
    result = proofs.start(proofs.contact_subject(conversation, browser_key), PHONE, "contact", "ip")
    Conversation.objects.filter(pk=conversation.pk).update(phone_verification_version=uuid.uuid4())
    data = ConfirmContactInput(phone=PHONE, confirmed=True, whatsapp_followup=False)
    with pytest.raises(proofs.VerificationError):
        proofs.confirm_contact(conversation, browser_key, result["id"], codes[0][1], data)
    conversation.refresh_from_db()
    assert not conversation.phone_verified_at and not conversation.prospect_id
    assert PhoneVerification.objects.get(pk=result["id"]).consumed_at is None
