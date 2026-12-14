from urllib.parse import parse_qs, urlparse

import pytest
from django.test import Client

from datalayer.models import User
from tests.test_appointments import reserve  # noqa: F401
from tests.test_appointments import setup as setup
from tests.test_http_workflows import send

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "failure", ["secret", "denied", "missing_refresh", "missing_scope", "invalid_identity"]
)
def test_oauth_rejects_incomplete_or_unbound_authorization(setup, settings, monkeypatch, failure):
    _, prop, conn, _ = setup
    settings.GOOGLE_CLIENT_ID = "test-client"
    settings.GOOGLE_CLIENT_SECRET = "test-secret"
    client = Client()
    user = User.objects.create_user(
        "calendar-errors@example.test", is_staff=True, is_superuser=True
    )
    client.force_login(user)
    base = f"/api/crm/advisors/{conn.advisor_id}/calendar"
    result = send(client, "POST", base + "/connect").json()
    state = parse_qs(urlparse(result["url"]).query)["state"][0]
    token = {
        "access_token": "test-access",
        "refresh_token": "test-refresh",
        "scope": "https://www.googleapis.com/auth/calendar.events.owned https://www.googleapis.com/auth/calendar.freebusy",
    }
    if failure == "missing_refresh":
        token.pop("refresh_token")
    if failure == "missing_scope":
        token["scope"] = "openid"
    monkeypatch.setattr("api.calendar_auth.token_exchange", lambda data: token)
    monkeypatch.setattr(
        "api.calendar_auth.google_request",
        lambda *a, **k: {
            "email": "test@example.test",
            "email_verified": False if failure == "invalid_identity" else True,
            "sub": "changed-subject",
        },
    )
    params = {"state": state, "code": "test-code"}
    if failure == "secret":
        params["state"] = state.split(".")[0] + ".wrong"
    if failure == "denied":
        params["error"] = "access_denied"
    response = client.get("/api/calendar/callback", params)
    assert (
        response.status_code == 302
        and "calendar_error=authorization_failed" in response["Location"]
    )
    assert client.get(base).json()["pending"] is None


def test_oauth_confirmation_requires_candidate_and_rejects_switch_during_live_visit(
    setup, settings, monkeypatch
):
    settings.GOOGLE_CLIENT_ID = "test-client"
    settings.GOOGLE_CLIENT_SECRET = "test-secret"
    _, _, conn, _ = setup
    user = User.objects.create_user(
        "calendar-confirm@example.test", is_staff=True, is_superuser=True
    )
    client = Client()
    client.force_login(user)
    base = f"/api/crm/advisors/{conn.advisor_id}/calendar"
    result = send(client, "POST", base + "/connect").json()
    state = parse_qs(urlparse(result["url"]).query)["state"][0]
    assert (
        send(
            client, "POST", base + "/confirm", {"authorization_id": state.split(".")[0]}
        ).status_code
        == 409
    )
    monkeypatch.setattr(
        "api.calendar_auth.token_exchange",
        lambda data: {
            "access_token": "test",
            "refresh_token": "test",
            "scope": "https://www.googleapis.com/auth/calendar.events.owned https://www.googleapis.com/auth/calendar.freebusy",
        },
    )
    monkeypatch.setattr(
        "api.calendar_auth.google_request",
        lambda *a, **k: {
            "email": "another@example.test",
            "email_verified": True,
            "sub": "another-subject",
        },
    )
    assert (
        client.get("/api/calendar/callback", {"state": state, "code": "test-code"}).status_code
        == 302
    )
    visit, _ = reserve(setup)
    assert (
        send(
            client, "POST", base + "/confirm", {"authorization_id": state.split(".")[0]}
        ).status_code
        == 409
    )
    visit.status = "cancelled"
    visit.save()
    assert (
        send(
            client, "POST", base + "/confirm", {"authorization_id": state.split(".")[0]}
        ).status_code
        == 200
    )
    conn.refresh_from_db()
    assert conn.subject == "another-subject"
    assert send(client, "POST", base + "/disconnect").json()["connected"] is False
    settings.GOOGLE_CLIENT_ID = ""
    assert send(client, "POST", base + "/connect").status_code == 409
