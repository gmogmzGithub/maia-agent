import hashlib
import uuid
from datetime import timedelta

import pytest
from django.core import signing
from django.test import Client
from django.utils import timezone

from datalayer.models import AccountThrottle, GoogleLocation, User
from tests.test_capture import draft  # noqa: F401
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
    assert send(client, "POST", path, {"action": "video_cancel"}).status_code == 200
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
