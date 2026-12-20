import hashlib
import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth.tokens import default_token_generator
from django.core import signing
from django.test import Client
from django.utils import timezone

from datalayer.models import AccountThrottle, Advisor, CaptureDelivery, GoogleLocation, User
from tests.test_capture import (
    approved,
    draft,  # noqa: F401
)
from tests.test_capture import owner as owner
from tests.test_google_locations import google as google  # noqa: F401
from tests.test_http_workflows import send

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "action,data,status",
    [
        ("login", {"email": "owner@example.com", "password": "wrong"}, 401),
        ("login", {"email": "owner@example.com", "password": "some-long-safe-password"}, 200),
        (
            "register",
            {
                "email": "owner@example.com",
                "phone": "+523312345678",
                "password": "another-long-safe-password",
            },
            409,
        ),
        ("resend", {}, 401),
        ("nonsense", {}, 422),
        ("reset", {"token": "invalid:wrong"}, 422),
    ],
)
def test_owner_account_actions_have_explicit_outcomes(owner, action, data, status):
    response = send(Client(), "POST", "/api/capture/account", {"action": action, **data})
    assert response.status_code == status, response.content


def test_email_proof_requires_the_account_that_received_the_link(owner):
    token = signing.dumps({"id": owner.pk, "email": owner.email}, salt="owner-email")
    guest = Client()
    assert (
        send(
            guest, "POST", "/api/capture/account", {"action": "verify", "token": token}
        ).status_code
        == 401
    )
    guest.force_login(owner)
    assert (
        send(
            guest, "POST", "/api/capture/account", {"action": "verify", "token": token}
        ).status_code
        == 200
    )
    assert send(guest, "POST", "/api/capture/account", {"action": "resend"}).status_code == 200
    no_phone = User.objects.create_user(
        "staff-login@example.test", "some-long-safe-password", is_staff=True
    )
    assert (
        send(
            Client(),
            "POST",
            "/api/capture/account",
            {"action": "login", "email": no_phone.email, "password": "some-long-safe-password"},
        ).status_code
        == 401
    )


def test_expired_owner_links_leave_email_and_password_unchanged(settings, monkeypatch):
    account = User.objects.create_user(
        "expiry@example.test", "test-expiry-password-890", phone="+523312775432"
    )
    date = timezone.now()
    monkeypatch.setattr(signing, "time", SimpleNamespace(time=lambda: date.timestamp()))
    monkeypatch.setattr(default_token_generator, "_now", lambda: date.replace(tzinfo=None))
    client = Client()
    client.force_login(account)
    path = "/api/capture/account"
    assert send(client, "POST", path, {"action": "resend"}).status_code == 200
    verification = CaptureDelivery.objects.get(recipient=account.email).body.split("#verify=")[1]
    assert send(
        Client(), "POST", path, {"action": "reset_request", "email": account.email}
    ).status_code == 200
    reset = CaptureDelivery.objects.get(recipient=account.email, event_key__startswith="reset:")
    token = reset.body.split("#reset=")[1]
    date += timedelta(seconds=max(86400, settings.PASSWORD_RESET_TIMEOUT) + 1)
    assert send(client, "POST", path, {"action": "verify", "token": verification}).status_code == 422
    assert send(
        Client(), "POST", path, {"action": "reset", "token": token, "password": "different-password-102"}
    ).status_code == 422
    assert client.get(path).json()["account"]["verified"] is False
    assert client.get("/api/capture/requests").status_code == 403
    assert send(Client(), "POST", path, {
        "action": "login", "email": account.email, "password": "test-expiry-password-890",
    }).status_code == 200


def test_invitation_expires_and_reissue_allows_only_the_latest_link(monkeypatch):
    admin = User.objects.create_user("invite-admin@example.test", is_staff=True, crm_role="admin")
    advisor = Advisor.objects.create(name="Asesor de invitación")
    staff, guest = Client(), Client()
    staff.force_login(admin)
    date = timezone.now()
    monkeypatch.setattr(signing, "time", SimpleNamespace(time=lambda: date.timestamp()))
    email = "new-team-member@example.test"
    path = "/api/team/invitation"

    def invite():
        response = send(staff, "POST", "/api/crm/team", {"advisor_id": advisor.pk, "email": email})
        assert response.status_code == 200, response.content
        return CaptureDelivery.objects.filter(recipient=email).latest("pk").body.split("token=")[1]

    def accept_invite(token):
        return send(guest, "POST", path, {"token": token, "password": "some-advisor-password-907"})

    expired = invite()
    date += timedelta(seconds=86401)
    assert guest.get(path, {"token": expired}).status_code == 422
    assert accept_invite(expired).status_code == 422
    superseded, current = invite(), invite()
    assert guest.get(path, {"token": superseded}).status_code == 404
    assert accept_invite(superseded).status_code == 404
    assert guest.get(path, {"token": current}).json()["email"] == email
    assert accept_invite(current).status_code == 200
    assert accept_invite(current).status_code == 404
    assert User.objects.filter(email=email).count() == 1


def test_open_capture_revalidates_an_inactive_owner_and_a_changed_staff_role(owner):
    capture, admin = approved(owner)
    operator = User.objects.create_user("new-role@example.test", is_staff=True, crm_role="admin")
    Advisor.objects.create(name="Asesor ajeno al expediente", user=operator)
    owner_client, crm, unchanged = Client(), Client(), Client()
    owner_client.force_login(owner)
    crm.force_login(operator)
    unchanged.force_login(admin)
    owner_path = f"/api/capture/requests/{capture.pk}"
    staff_path = f"/api/crm/captures/{capture.pk}"
    current = crm.get(staff_path).json()
    assert current["revision"] == owner_client.get(owner_path).json()["revision"]
    User.objects.filter(pk=owner.pk).update(is_active=False)
    User.objects.filter(pk=operator.pk).update(crm_role="advisor")
    assert owner_client.get(owner_path).status_code == 401
    assert send(owner_client, "POST", owner_path, {
        "action": "accept", "revision": current["revision"], "accepted": True,
    }).status_code == 401
    assert crm.get(staff_path).status_code == 403
    assert send(crm, "POST", staff_path, {
        "action": "reject", "revision": current["revision"], "summary": "Cambio ajeno",
    }).status_code == 403
    verified = unchanged.get(staff_path).json()
    assert verified["status"] == "approved" and verified["revision"] == current["revision"]
    assert verified["events"] == current["events"]


def test_invalid_json_method_and_throttle_are_consistent(owner):
    client = Client()
    client.force_login(owner)
    assert (
        client.post("/api/capture/account", data="[]", content_type="application/json").status_code
        == 422
    )
    assert (
        client.patch("/api/capture/account", data="{}", content_type="application/json").status_code
        == 405
    )
    key = hashlib.sha256(b"resend:127.0.0.1").hexdigest()
    AccountThrottle.objects.create(key=key, started_at=timezone.now(), count=12)
    assert send(client, "POST", "/api/capture/account", {"action": "resend"}).status_code == 429
    AccountThrottle.objects.update(started_at=timezone.now() - timedelta(hours=1))
    assert send(client, "POST", "/api/capture/account", {"action": "resend"}).status_code == 200
    incomplete = User.objects.create_user("no-phone-owner@example.test")
    client.force_login(incomplete)
    assert client.get("/api/capture/requests").status_code == 403


def test_owner_can_rotate_reorder_remove_photos_and_manage_video_link(owner):
    from io import BytesIO

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    from datalayer.capture_assets import upload

    capture = draft(owner, photos=0)
    for _ in range(2):
        image = BytesIO()
        Image.new("RGB", (80, 60), "green").save(image, "PNG")
        capture = upload(
            owner,
            capture.pk,
            "photo",
            uuid.uuid4(),
            SimpleUploadedFile("photo.png", image.getvalue()),
        )
    client = Client()
    client.force_login(owner)
    path = f"/api/capture/requests/{capture.pk}"
    ids = list(capture.assets.values_list("pk", flat=True))
    assert send(client, "PUT", "/api/capture/requests").status_code == 405
    assert send(client, "PUT", path).status_code == 405
    assert client.get(path + "/upload").status_code == 405
    assert client.get(path + "/contract").status_code == 404
    response = send(
        client,
        "POST",
        path,
        {"action": "rotate", "asset_id": str(ids[0]), "revision": capture.revision},
    )
    assert response.status_code == 200, response.content
    revision = response.json()["revision"]
    response = send(
        client,
        "POST",
        path,
        {"action": "reorder", "ids": [str(i) for i in reversed(ids)], "revision": revision},
    )
    assert response.status_code == 200, response.content
    revision = response.json()["revision"]
    response = send(client, "POST", path, {"action": "reorder", "ids": [], "revision": revision})
    assert response.status_code == 422
    response = send(
        client,
        "POST",
        path,
        {"action": "video_link", "links": ["https://example.test/video"], "revision": revision},
    )
    assert response.status_code == 200, response.content
    assert send(client, "POST", path, {"action": "video_cancel"}).status_code == 422
    assert send(client, "POST", path, {"action": "video_cancel", "attempt_id": str(uuid.uuid4())}).status_code == 200
    assert send(client, "POST", path, {"action": "accept", "accepted": False}).status_code == 422
    assert send(client, "POST", path, {"action": "unknown"}).status_code == 422
    assert send(client, "POST", f"/api/capture/assets/{ids[0]}").status_code == 405
    assert send(client, "DELETE", f"/api/capture/assets/{ids[0]}").status_code == 200
    assert client.get(f"/api/capture/assets/{ids[0]}").status_code == 404


@pytest.mark.parametrize(
    "value,status",
    [
        ({"action": "suggest", "text": "ab"}, 422),
        ({"action": "resolve", "place_id": ""}, 422),
        ({"action": "resolve", "place_id": "x" * 256}, 422),
        ({"action": "nonsense"}, 422),
    ],
)
def test_location_search_rejects_invalid_input_without_provider_calls(owner, google, value, status):
    client = Client()
    client.force_login(owner)
    response = send(client, "POST", "/api/location/search", value)
    assert response.status_code == status
    assert not google


def test_location_requires_owner_or_authorized_team_and_respects_quota(owner, google, settings):
    from tests.test_operational_work import advisor_account

    capture = draft(owner, photos=0)
    client = Client()
    client.force_login(owner)
    assert (
        send(
            Client(), "POST", "/api/location/search", {"action": "suggest", "text": "Calle"}
        ).status_code
        == 401
    )
    assert (
        send(
            client,
            "POST",
            "/api/location/search",
            {"action": "suggest", "text": "Calle", "capture_id": str(capture.pk)},
        ).status_code
        == 403
    )
    user, advisor, staff = advisor_account()
    assert (
        send(
            staff,
            "POST",
            "/api/location/search",
            {"action": "suggest", "text": "Calle", "capture_id": str(capture.pk)},
        ).status_code
        == 403
    )
    capture.advisor = advisor
    capture.save()
    response = send(
        staff,
        "POST",
        "/api/location/search",
        {"action": "suggest", "text": "Calle", "capture_id": str(capture.pk)},
    )
    assert response.status_code == 200
    point = GoogleLocation.objects.create(
        owner=owner,
        place_id="test",
        latitude=20.5,
        longitude=-103.4,
        expires_at=timezone.now() + timedelta(days=1),
    )
    assert staff.get(f"/api/location/points/{point.pk}").status_code == 403
    capture.data = {**capture.data, "location_ref": str(point.pk)}
    capture.save()
    assert staff.get(f"/api/location/points/{point.pk}").status_code == 200
    settings.GOOGLE_MAPS_BROWSER_KEY = ""
    assert send(client, "POST", "/api/location/map-session").status_code == 503
    settings.GOOGLE_MAPS_BROWSER_KEY = "test-only"
    settings.GOOGLE_LOCATION_MONTHLY_LIMITS = {**settings.GOOGLE_LOCATION_MONTHLY_LIMITS, "maps": 0}
    assert send(client, "POST", "/api/location/map-session").status_code == 503


def test_owner_phone_proof_rejects_unknown_actions_and_missing_authorization(owner):
    client = Client()
    client.force_login(owner)
    assert (
        send(
            Client(),
            "POST",
            "/api/phone-verification",
            {"purpose": "owner", "action": "status", "phone": owner.phone},
        ).status_code
        == 401
    )
    assert (
        send(client, "POST", "/api/phone-verification", {"purpose": "nonsense"}).status_code == 422
    )
    assert (
        send(
            client, "POST", "/api/phone-verification", {"purpose": "owner", "action": "nonsense"}
        ).status_code
        == 422
    )
    assert (
        send(
            client,
            "POST",
            "/api/phone-verification",
            {"purpose": "owner", "action": "start", "phone": "+523312345679", "password": "wrong"},
        ).status_code
        == 403
    )
    assert (
        send(
            client,
            "POST",
            "/api/phone-verification",
            {"purpose": "owner", "action": "status", "phone": owner.phone},
        ).json()["id"]
        is None
    )
