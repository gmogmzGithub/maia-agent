"""Provider fault injection through workers, signed callbacks and customer APIs."""

import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import httpx
import pytest
from django.db import connections
from django.test import Client
from django.utils import timezone

from datalayer.models import (
    Conversation,
    Message,
    User,
    WhatsAppDelivery,
    WhatsAppEvent,
    WhatsAppTemplate,
)
from tests.test_capture import approved
from tests.test_capture import owner as owner
from tests.test_increment import post
from tests.test_owner_notices import configure, whatsapp_row
from tests.test_phone_verification import owner_client
from worker import tasks
from worker.capture_delivery import deliver
from worker.whatsapp import WhatsAppError, sync_templates
from worker.whatsapp import deliver as deliver_conversation

pytestmark = pytest.mark.django_db(transaction=True)


def owner_status(owner, capture):
    client = Client()
    client.force_login(owner)
    response = client.get(f"/api/capture/requests/{capture.pk}")
    assert response.status_code == 200
    return next(n["status"] for n in response.json()["owner_notices"] if n["channel"] == "whatsapp")


@pytest.mark.parametrize(
    "identifier", [None, True, 12, {"unexpected": "value"}, " ", "x" * 129, "x" * 257]
)
def test_owner_oversized_receipt_is_uncertain_and_cannot_crash_or_resend(
    owner, settings, identifier
):
    configure(settings)
    capture, _ = approved(owner)
    row, sent = whatsapp_row(capture), []

    def provider(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"messages": [{"id": identifier}]})

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        deliver(row.pk, client)
        deliver(row.pk, client)
    assert owner_status(owner, capture) == "uncertain"
    assert len(sent) == 1


@pytest.mark.parametrize("identifier", [True, 12, {"unexpected": "value"}, " ", "x" * 257])
def test_otp_malformed_receipt_never_claims_a_successful_send(settings, monkeypatch, identifier):
    configure(settings)
    settings.PHONE_VERIFICATION_SIMULATED = False
    settings.WHATSAPP_AUTH_TEMPLATE = "owner_auth"
    client, headers, owner = owner_client()
    provider = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"messages": [{"id": identifier}]})
        )
    )
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: provider)
    response = post(
        client,
        "/api/phone-verification",
        {
            "purpose": "owner",
            "action": "start",
            "phone": owner.phone,
        },
        headers,
    )
    assert response.status_code == 200
    assert response.json()["status"] == "uncertain"
    assert "development_code" not in response.json()


@pytest.mark.parametrize("identifier", [None, True, 12, {"unexpected": "value"}, " "])
def test_conversational_receipt_must_be_an_opaque_nonempty_string(owner, settings, identifier):
    configure(settings)
    conversation = Conversation.objects.create(
        channel="whatsapp",
        whatsapp_sender="523312345678",
        last_whatsapp_at=timezone.now(),
    )
    message = Message.objects.create(conversation=conversation, role="assistant", text="Hola")
    row = WhatsAppDelivery.objects.create(
        conversation=conversation,
        message=message,
        recipient=conversation.whatsapp_sender,
        event_key="receipt-type",
        payload={"type": "text", "text": {"body": "Hola"}},
    )
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, json={"messages": [{"id": identifier}]})
        )
    ) as client:
        deliver_conversation(row.pk, client)
        deliver_conversation(row.pk, client)
    staff = User.objects.create_user("admin@example.test", is_staff=True, crm_role="admin")
    browser = Client()
    browser.force_login(staff)
    response = browser.get(f"/api/crm/conversations/{conversation.pk}")
    assert response.status_code == 200
    assert response.json()["messages"][-1]["delivery_status"] == "uncertain"


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_webhook_non_ascii_authentication_is_rejected_without_server_error(settings, method):
    settings.META_APP_SECRET = "external-test-secret"
    settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN = "verify-test"
    browser = Client()
    if method == "GET":
        response = browser.get(
            "/api/whatsapp/webhook",
            {
                "hub.mode": "subscribe",
                "hub.verify_token": "inválido",
                "hub.challenge": "123",
            },
        )
    else:
        response = browser.post(
            "/api/whatsapp/webhook",
            data="{}",
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256="sha256=inválido",
        )
    assert response.status_code == 403


def signed_status(settings, row, token, status):
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": settings.WHATSAPP_BUSINESS_ACCOUNT_ID,
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": settings.WHATSAPP_PHONE_NUMBER_ID},
                            "statuses": [
                                {
                                    "id": "wamid.pipeline",
                                    "status": status,
                                    "recipient_id": row.recipient.lstrip("+"),
                                    "timestamp": str(int(timezone.now().timestamp())),
                                    "biz_opaque_callback_data": token,
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    raw = json.dumps(payload).encode()
    signature = (
        "sha256=" + hmac.new(settings.META_APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    )
    response = Client().post(
        "/api/whatsapp/webhook",
        data=raw,
        content_type="application/json",
        HTTP_X_HUB_SIGNATURE_256=signature,
    )
    assert response.status_code == 200
    for event_id in WhatsAppEvent.objects.filter(status="queued").values_list("pk", flat=True):
        tasks.process_whatsapp_event(event_id)


@pytest.mark.parametrize("http_outcome", ["receipt", "timeout", "rejection"])
@pytest.mark.parametrize(
    "sequence,expected",
    [
        (["delivered", "sent", "failed"], "delivered"),
        (["read", "delivered", "sent", "failed"], "read"),
        (["sent", "delivered", "read", "read"], "read"),
    ],
)
def test_signed_callback_pipeline_wins_over_late_http_result(
    owner,
    settings,
    http_outcome,
    sequence,
    expected,
):
    configure(settings)
    settings.WHATSAPP_BUSINESS_ACCOUNT_ID = "external-account"
    settings.META_APP_SECRET = "external-signing-secret"
    capture, _ = approved(owner)
    row, calls = whatsapp_row(capture), []

    def provider(request):
        calls.append(request)
        token = json.loads(request.content)["biz_opaque_callback_data"]
        for status in sequence:
            signed_status(settings, row, token, status)
        if http_outcome == "timeout":
            raise httpx.ReadTimeout("Response lost after acceptance")
        return httpx.Response(
            400 if http_outcome == "rejection" else 200,
            json={"messages": [{"id": "wamid.pipeline"}]},
        )

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        deliver(row.pk, client)
        deliver(row.pk, client)
    assert owner_status(owner, capture) == expected
    assert len(calls) == 1


def test_crashed_send_recovers_without_replay_and_late_signed_receipt_resolves_it(
    owner,
    settings,
    monkeypatch,
):
    configure(settings)
    settings.WHATSAPP_BUSINESS_ACCOUNT_ID = "external-account"
    settings.META_APP_SECRET = "external-signing-secret"
    capture, _ = approved(owner)
    row, accepted = whatsapp_row(capture), []

    def provider(request):
        accepted.append(json.loads(request.content))
        raise SystemExit("Worker terminated after the provider accepted the request")

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        with pytest.raises(SystemExit):
            deliver(row.pk, client)
        assert owner_status(owner, capture) == "sending"
        later = timezone.now() + timedelta(minutes=11)
        monkeypatch.setattr(timezone, "now", lambda: later)
        tasks.maintain_captures(0)
        deliver(row.pk, client)
    assert owner_status(owner, capture) == "uncertain"
    signed_status(settings, row, accepted[0]["biz_opaque_callback_data"], "delivered")
    assert owner_status(owner, capture) == "delivered"
    assert len(accepted) == 1


@pytest.mark.parametrize("uncertain", [False, True])
def test_otp_real_http_contract_confirms_only_the_original_session(
    settings,
    monkeypatch,
    uncertain,
):
    configure(settings)
    settings.PHONE_VERIFICATION_SIMULATED = False
    settings.WHATSAPP_AUTH_TEMPLATE = "owner_auth"
    browser, headers, owner = owner_client()
    payloads = []

    def provider(request):
        payloads.append(json.loads(request.content))
        if uncertain:
            raise httpx.ReadTimeout("Request accepted but response lost")
        return httpx.Response(200, json={"messages": [{"id": "wamid.auth"}]})

    transport = httpx.Client(transport=httpx.MockTransport(provider))
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: transport)
    response = post(
        browser,
        "/api/phone-verification",
        {
            "purpose": "owner",
            "action": "start",
            "phone": owner.phone,
        },
        headers,
    )
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == ("uncertain" if uncertain else "sent")
    code = payloads[0]["template"]["components"][0]["parameters"][0]["text"]
    confirmation = {"purpose": "owner", "action": "confirm", "id": result["id"], "code": code}
    other = Client(enforce_csrf_checks=True)
    other.force_login(owner)
    other_headers = {"HTTP_X_CSRFTOKEN": other.get("/api/session").json()["csrf_token"]}
    assert post(other, "/api/phone-verification", confirmation, other_headers).status_code == 422
    confirmed = post(browser, "/api/phone-verification", confirmation, headers)
    assert confirmed.status_code == 200 and confirmed.json()["account"]["phone_verified"]
    assert post(browser, "/api/phone-verification", confirmation, headers).status_code == 422
    assert len(payloads) == 1


@pytest.mark.parametrize(
    "catalog",
    [
        {},
        {"data": None},
        {"data": {}},
        {"data": "invalid"},
        [],
        {"data": [None]},
        {"data": [{}]},
        {"data": [{"name": 42, "language": "es_MX", "status": "APPROVED", "components": []}]},
        {"data": [{"name": "test", "language": "es_MX", "status": "APPROVED", "components": None}]},
        {
            "data": [
                {"name": "test", "language": "es_MX", "status": "APPROVED", "components": [None]}
            ]
        },
        {
            "data": [
                {
                    "name": "test",
                    "language": "es_MX",
                    "status": "APPROVED",
                    "components": [{"type": "BODY", "text": {}}],
                }
            ]
        },
        {"data": [], "paging": None},
        {"data": [], "paging": {"next": "https://graph.example.test/next"}},
        {
            "data": [],
            "paging": {"next": "https://graph.example.test/next", "cursors": {"after": 42}},
        },
    ],
)
def test_malformed_template_catalog_never_invalidates_approved_templates(settings, catalog):
    configure(settings)
    settings.WHATSAPP_BUSINESS_ACCOUNT_ID = "external-account"
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=catalog))
    ) as client:
        with pytest.raises(WhatsAppError, match="invalid_template_catalog"):
            sync_templates(client)
    assert WhatsAppTemplate.objects.get(name="owner_approval").status == "APPROVED"


@pytest.mark.parametrize("buttons", [None, {}, [None]])
def test_malformed_owner_template_buttons_cannot_replace_the_approved_catalog(settings, buttons):
    configure(settings)
    settings.WHATSAPP_BUSINESS_ACCOUNT_ID = "external-account"
    catalog = {
        "data": [
            {
                "name": "owner_approval",
                "language": "es_MX",
                "status": "APPROVED",
                "components": [
                    {"type": "BODY", "text": "Propiedad {{1}}"},
                    {"type": "BUTTONS", "buttons": buttons},
                ],
            }
        ]
    }
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=catalog))
    ) as client:
        with pytest.raises(WhatsAppError, match="invalid_template_catalog"):
            sync_templates(client)
    assert WhatsAppTemplate.objects.get(name="owner_approval").status == "APPROVED"


def test_two_workers_cannot_transmit_the_same_owner_notice(owner, settings):
    configure(settings)
    capture, _ = approved(owner)
    row = whatsapp_row(capture)
    transmitting, finish = Event(), Event()
    requests = []

    def provider(request):
        requests.append(request)
        transmitting.set()
        assert finish.wait(5), "First worker never received completion signal"
        return httpx.Response(200, json={"messages": [{"id": "wamid.concurrent"}]})

    def worker(client):
        try:
            deliver(row.pk, client)
        finally:
            connections.close_all()

    with (
        httpx.Client(transport=httpx.MockTransport(provider)) as client,
        ThreadPoolExecutor(2) as pool,
    ):
        first = pool.submit(worker, client)
        try:
            assert transmitting.wait(5)
            assert owner_status(owner, capture) == "sending"
            pool.submit(worker, client).result(timeout=5)
        finally:
            finish.set()
        first.result(timeout=5)
    assert len(requests) == 1
    assert owner_status(owner, capture) == "sent"
