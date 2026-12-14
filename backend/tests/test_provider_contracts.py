"""Provider adapters keep privacy and reject malformed or ambiguous responses."""


import httpx
import pytest
from django.db import transaction

from datalayer.capture_mail import configuration
from tests.test_appointments import setup as setup
from tests.test_easybroker import connection  # noqa: F401
from tests.test_easybroker import team as team
from worker import whatsapp
from worker.easybroker import Client, ProviderError
from worker.google_calendar import (
    CalendarError,
    GoogleCalendar,
    access_token,
    decrypt,
    encrypt,
    google_request,
)
from worker.telegram_transport import send

pytestmark = pytest.mark.django_db(transaction=True)


def http(response):
    return httpx.Client(transport=httpx.MockTransport(lambda request: response))


@pytest.mark.parametrize(
    "raw",
    [
        [],
        {"content": None},
        {"content": [{}] * 101},
        {"content": [], "pagination": None},
        {"content": [], "pagination": {"page": 2, "next_page": None}},
        {"content": [], "pagination": {"page": 1, "next_page": None, "limit": True, "total": 0}},
        {"content": [{}], "pagination": {"page": 1, "next_page": None, "limit": 1, "total": 0}},
        {"content": [], "pagination": {"page": 1, "next_page": 5, "limit": 100, "total": 0}},
        {
            "content": [],
            "pagination": {
                "page": 1,
                "next_page": "https://evil.example.test/v1/listing_statuses?page=2",
                "limit": 100,
                "total": 0,
            },
        },
        {
            "content": [],
            "pagination": {
                "page": 1,
                "next_page": "https://api.stagingeb.com/v1/listing_statuses?page=2",
                "limit": 100,
                "total": 0,
            },
        },
    ],
)
def test_easybroker_rejects_malformed_pages_without_following_provider_urls(team, raw):
    client = Client(
        connection(team), httpx.MockTransport(lambda request: httpx.Response(200, json=raw))
    )
    with pytest.raises((ProviderError, ValueError)):
        client.statuses(1)


@pytest.mark.parametrize(
    "item", [None, {"public_id": "EB-1", "updated_at": "2026-12-01T12:00:00Z", "status": 5}]
)
def test_easybroker_status_records_are_typed(team, item):
    raw = {
        "content": [item],
        "pagination": {"page": 1, "next_page": None, "limit": 100, "total": 1},
    }
    with pytest.raises(ProviderError, match="invalid_status"):
        Client(
            connection(team), httpx.MockTransport(lambda request: httpx.Response(200, json=raw))
        ).statuses(1)


@pytest.mark.parametrize("status,code", [(404, "not_found"), (302, "invalid_response")])
def test_easybroker_does_not_treat_redirect_or_missing_record_as_success(team, status, code):
    client = Client(connection(team), httpx.MockTransport(lambda request: httpx.Response(status)))
    with pytest.raises(ProviderError, match=code):
        client.detail("EB-1")
    with pytest.raises(ProviderError, match="invalid_route"):
        client.get("/accounts")


@pytest.mark.parametrize(
    "status,body,expected",
    [
        (400, {}, "meta_http_400"),
        (400, {"error": []}, "meta_http_400"),
        (400, [], "meta_http_400"),
        (401, {"error": {}}, "whatsapp_auth_failed"),
        (400, {"error": {"code": 190}}, "whatsapp_auth_failed"),
        (400, {"error": {"code": 190, "error_subcode": 463}}, "whatsapp_token_expired"),
    ],
)
def test_whatsapp_errors_reveal_only_safe_codes(status, body, expected):
    assert whatsapp.provider_error(httpx.Response(status, json=body)) == expected
    assert whatsapp.provider_error(httpx.Response(500, text="not-json")) == "meta_http_500"


def test_whatsapp_request_requires_configuration_and_no_open_transaction(settings):
    settings.WHATSAPP_ACCESS_TOKEN = ""
    with pytest.raises(whatsapp.WhatsAppError, match="not_configured"):
        whatsapp.request("GET", "test")
    with transaction.atomic(), pytest.raises(RuntimeError, match="inside_transaction"):
        whatsapp.request("GET", "test")
    settings.WHATSAPP_BUSINESS_ACCOUNT_ID = ""
    with pytest.raises(whatsapp.WhatsAppError, match="business_account_required"):
        whatsapp.check_credentials()
    with pytest.raises(whatsapp.WhatsAppError, match="business_account_required"):
        whatsapp.sync_templates()


def test_whatsapp_template_sync_rejects_provider_errors_and_unbounded_pagination(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "test"
    settings.WHATSAPP_PHONE_NUMBER_ID = "test"
    settings.WHATSAPP_API_VERSION = "v25.0"
    settings.WHATSAPP_BUSINESS_ACCOUNT_ID = "test"
    with (
        http(httpx.Response(401, json={})) as client,
        pytest.raises(whatsapp.WhatsAppError, match="auth_failed"),
    ):
        whatsapp.check_credentials(client)
    with (
        http(httpx.Response(500, json={})) as client,
        pytest.raises(whatsapp.WhatsAppError, match="template_sync_failed"),
    ):
        whatsapp.sync_templates(client)
    urls = []

    def page(request):
        urls.append(str(request.url))
        return httpx.Response(
            200,
            json={
                "data": [],
                "paging": {
                    "next": "https://evil.example.test/secret",
                    "cursors": {"after": "next token"},
                },
            },
        )

    with (
        httpx.Client(transport=httpx.MockTransport(page)) as client,
        pytest.raises(whatsapp.WhatsAppError, match="catalog_too_large"),
    ):
        whatsapp.sync_templates(client)
    assert len(urls) == 20 and all(url.startswith("https://graph.facebook.com/") for url in urls)


@pytest.mark.parametrize(
    "provider,sender,host,expected",
    [
        ("invalid", "maia@example.test", "smtp.example.test", "proveedor"),
        ("django", "maia@example.com", "smtp.example.test", "remitente"),
        ("django", "invalid", "smtp.example.test", "remitente"),
        ("django", "maia@example.test", "localhost", "SMTP"),
    ],
)
def test_mail_configuration_reports_actionable_issues(settings, provider, sender, host, expected):
    settings.CAPTURE_EMAIL_PROVIDER = provider
    settings.EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    settings.DEFAULT_FROM_EMAIL = sender
    settings.EMAIL_HOST = host
    result = configuration()
    assert not result["ready"] and any(expected in issue for issue in result["issues"])


def test_calendar_cipher_and_transport_report_safe_failures(settings):
    settings.CALENDAR_ENCRYPTION_KEY = "invalid"
    with pytest.raises(CalendarError, match="key_not_configured"):
        encrypt({"access_token": "never-print"})
    with pytest.raises(CalendarError, match="key_unavailable"):
        decrypt("invalid")
    with transaction.atomic(), pytest.raises(RuntimeError, match="inside_transaction"):
        google_request("GET", "https://example.test")
    with http(httpx.Response(200, content=b"")) as client:
        assert google_request("DELETE", "https://example.test", client=client) == {}
    with (
        http(httpx.Response(403, json={})) as client,
        pytest.raises(CalendarError, match="http_403"),
    ):
        google_request("GET", "https://example.test", client=client)
    with (
        http(httpx.Response(200, text="not-json")) as client,
        pytest.raises(CalendarError, match="response_unknown"),
    ):
        google_request("GET", "https://example.test", client=client)


@pytest.mark.parametrize("status", [400, 500])
def test_calendar_refresh_distinguishes_disconnection_from_temporary_failure(
    setup, status
):
    _, _, conn, _ = setup
    conn.credentials = encrypt({"refresh_token": "test-refresh", "expires_at": 0})
    conn.save()
    with http(httpx.Response(status, json={})) as client, pytest.raises(CalendarError):
        access_token(conn, client)
    conn.refresh_from_db()
    assert conn.connected is (status == 500)


def test_calendar_refresh_persists_new_access_token_and_detects_connection_change(setup):
    _, _, conn, start = setup
    conn.credentials = encrypt({"refresh_token": "test-refresh", "expires_at": 0})
    conn.save()
    with http(
        httpx.Response(200, json={"access_token": "new-test-token", "expires_in": 3600})
    ) as client:
        assert access_token(conn, client) == "new-test-token"
    conn.refresh_from_db()
    assert decrypt(conn.credentials)["access_token"] == "new-test-token"
    conn.connected = False
    conn.save()
    with pytest.raises(CalendarError, match="disconnected"):
        access_token(conn)
    with pytest.raises(CalendarError, match="disconnected"):
        GoogleCalendar(conn).event("event-id")


@pytest.mark.parametrize(
    "response,expected",
    [
        ({"ok": False}, "private_chat_unavailable"),
        ({"ok": True, "result": {"type": "group", "id": 1}}, "private_chat_required"),
    ],
)
def test_telegram_validates_destination_before_sending(settings, response, expected):
    settings.TELEGRAM_BOT_TOKEN = "test"
    with http(httpx.Response(200, json=response)) as client:
        assert send({"chat_id": "1", "text": "private"}, client=client) == ("failed", expected, "")
