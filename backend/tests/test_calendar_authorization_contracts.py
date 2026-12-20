from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from django.test import Client

from datalayer.appointments import LOCAL, visit_time
from datalayer.models import Advisor, CalendarConnection, User
from tests.test_appointments import reserve
from tests.test_appointments import setup as setup
from tests.test_http_workflows import send
from tests.test_increment import browser
from worker.appointments import inspect_appointment
from worker.google_calendar import CalendarError, encrypt

pytestmark = pytest.mark.django_db(transaction=True)


def test_existing_visit_retains_responsible_and_local_date_when_oauth_expires(setup, monkeypatch):
    conversation, prop, original, day = setup
    visitor, _ = browser()
    conversation.browser_id = visitor.session["browser_id"]
    conversation.save(update_fields=["browser_id"])
    day = day.astimezone(LOCAL).replace(hour=17, minute=30)
    prop.visit_windows = [{"day": day.weekday(), "start": "17:00", "end": "19:00"}]
    prop.save(update_fields=["visit_windows"])
    visit, provider = reserve((conversation, prop, original, day))
    assert visit.status == "confirmed"
    assert visit.start.astimezone(UTC).date() < visit.end.astimezone(UTC).date()
    staff = Client()
    staff.force_login(User.objects.create_user("agenda@example.test", is_staff=True))
    prospect_path = f"/api/conversations/{conversation.pk}"

    def verify_appointment(status):
        crm = staff.get("/api/crm/appointments").json()[0]
        public = visitor.get(prospect_path).json()["appointments"][0]
        for view in (crm, public):
            assert (view["id"], view["status"], view["advisor"]) == (
                str(visit.pk), status, original.advisor.name,
            )
            assert view["timezone"] == "America/Mexico_City"
            start, end = (datetime.fromisoformat(view[key]).astimezone(LOCAL) for key in ("start", "end"))
            assert start.date() == end.date() == day.date()
            assert visit_time(start, end).endswith("de 17:30 a 18:30")
        return crm

    verify_appointment("confirmed")
    replacement = Advisor.objects.create(name="PRUEBA · Nuevo responsable de ficha")
    CalendarConnection.objects.create(advisor=replacement, subject="independent", connected=True)
    prop.advisor = replacement
    prop.save(update_fields=["advisor"])
    original.credentials = encrypt({
        "access_token": "expired",
        "refresh_token": "revoked",
        "expires_at": (day - timedelta(days=10)).timestamp(),
    })
    original.save(update_fields=["credentials"])

    def reject_refresh(data, client):
        assert data == {"grant_type": "refresh_token", "refresh_token": "revoked"}
        raise CalendarError("google_http_400", 400)

    monkeypatch.setattr("worker.google_calendar.token_exchange", reject_refresh)
    inspect_appointment(visit.pk)
    visit.refresh_from_db()
    original.refresh_from_db()
    assert not original.connected and visit.connection_id == original.pk
    assert verify_appointment("review")["observed"] == {"unavailable": "calendar_disconnected"}
    assert provider.inserts == 1 and provider.deletes == 0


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
