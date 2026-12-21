import json

import httpx
import pytest
from django.core import mail
from django.db import connection, transaction
from django.utils import timezone

from datalayer.capture_catalog import CONTRACT_VERSION
from datalayer.captures import accept, output, request_acceptance, review
from datalayer.inventory import set_publication
from datalayer.models import WhatsAppTemplate
from datalayer.owner_notices import apply_whatsapp_status
from tests.test_capture import approved
from tests.test_capture import owner as owner  # noqa: F401
from worker.capture_delivery import deliver

pytestmark = pytest.mark.django_db(transaction=True)


def whatsapp_row(capture):
    return capture.deliveries.get(channel="whatsapp", attachment__notice="approval")


def configure(settings):
    settings.WHATSAPP_ACCESS_TOKEN = "test-token"
    settings.WHATSAPP_PHONE_NUMBER_ID = "test-number"
    settings.WHATSAPP_API_VERSION = "v21.0"
    settings.WHATSAPP_OWNER_APPROVAL_TEMPLATE = "owner_approval"
    settings.WHATSAPP_OWNER_LANGUAGE = "es_MX"
    WhatsAppTemplate.objects.create(
        name="owner_approval",
        language="es_MX",
        body="Tu propiedad {{1}} fue aprobada",
        fields=["1"],
        status="APPROVED",
        enabled=True,
        synced_at=timezone.now(),
    )


def test_approval_default_whatsapp_deduplicates_and_simulation_never_sends(
    owner, settings, monkeypatch
):
    settings.DEBUG, settings.PHONE_VERIFICATION_SIMULATED = True, True
    capture, _ = approved(owner)
    row = whatsapp_row(capture)
    monkeypatch.setattr(
        "worker.owner_whatsapp.send", lambda *a, **k: pytest.fail("Simulation must not send")
    )
    request_acceptance(capture)
    assert capture.deliveries.filter(channel="whatsapp", attachment__notice="approval").count() == 1
    deliver(row.pk)
    deliver(row.pk)
    row.refresh_from_db()
    assert row.status == "simulated" and row.attempts == 0
    notice = next(n for n in output(capture)["owner_notices"] if n["channel"] == "whatsapp")
    assert notice == {"channel": "whatsapp", "notice": "approval", "status": "simulated"}
    assert "send_token" not in json.dumps(output(capture))


def test_email_failure_does_not_block_simulated_whatsapp_or_acceptance(
    owner, settings, monkeypatch
):
    settings.DEBUG, settings.PHONE_VERIFICATION_SIMULATED = True, True
    capture, _ = approved(owner)
    monkeypatch.setattr(
        "django.core.mail.EmailMultiAlternatives.send",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("provider down")),
    )
    email = capture.deliveries.get(channel="email", attachment__kind="capture_contract")
    deliver(email.pk)
    deliver(whatsapp_row(capture).pk)
    email.refresh_from_db()
    assert email.status == "uncertain"
    assert whatsapp_row(capture).status == "simulated"
    assert accept(capture.pk, owner, capture.revision, CONTRACT_VERSION).status == "accepted"


@pytest.mark.parametrize("change", ["phone", "simulated_proof", "unverified"])
def test_real_delivery_requires_current_real_phone(owner, settings, change):
    configure(settings)
    capture, _ = approved(owner)
    row = whatsapp_row(capture)
    if change == "phone":
        owner.phone = "+523312345679"
    elif change == "simulated_proof":
        owner.phone_verification_simulated = True
    else:
        owner.phone_verified_at = None
    owner.save()
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: pytest.fail("Must not send"))
    ) as client:
        deliver(row.pk, client=client)
    row.refresh_from_db()
    assert row.status == "blocked" and row.error_code == "owner_phone_not_verified"


@pytest.mark.parametrize(
    "response_status, expected", [(200, "sent"), (400, "failed"), (500, "uncertain")]
)
def test_real_transport_uses_owner_template_and_does_not_retry(
    owner, settings, response_status, expected
):
    configure(settings)
    capture, _ = approved(owner)
    row, calls = whatsapp_row(capture), []

    def handle(request):
        assert not connection.in_atomic_block
        payload = json.loads(request.content)
        calls.append(payload)
        assert payload["template"]["name"] == "owner_approval"
        assert payload["template"]["components"][1]["parameters"][0]["text"] == str(capture.pk)
        return httpx.Response(response_status, json={"messages": [{"id": "wamid.owner"}]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        deliver(row.pk, client=client)
        deliver(row.pk, client=client)
    row.refresh_from_db()
    assert row.status == expected and len(calls) == 1
    assert row.attempts == 1


def test_receipt_before_response_is_preserved_and_cannot_regress(owner, settings):
    configure(settings)
    capture, _ = approved(owner)
    row = whatsapp_row(capture)

    def handle(request):
        data = json.loads(request.content)
        with transaction.atomic():
            apply_whatsapp_status(
                {
                    "id": "wamid.owner",
                    "status": "delivered",
                    "recipient_id": row.recipient.lstrip("+"),
                    "biz_opaque_callback_data": data["biz_opaque_callback_data"],
                }
            )
        return httpx.Response(200, json={"messages": [{"id": "wamid.owner"}]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        deliver(row.pk, client=client)
    row.refresh_from_db()
    assert row.status == "delivered" and row.provider_id == "wamid.owner"
    with transaction.atomic():
        apply_whatsapp_status(
            {"id": "wamid.owner", "status": "failed", "recipient_id": row.recipient.lstrip("+")}
        )
    row.refresh_from_db()
    assert row.status == "delivered"


def test_late_response_cannot_finish_a_new_whatsapp_attempt(owner, settings):
    from datalayer.deliveries import DeliveryAttempt, retry_capture_delivery
    from datalayer.models import CaptureDelivery

    configure(settings)
    capture, _ = approved(owner)
    row = whatsapp_row(capture)
    with transaction.atomic():
        row = CaptureDelivery.objects.select_for_update().get(pk=row.pk)
        row.provider = "meta"
        row.attachment = {**row.attachment, "send_token": "first"}
        first = DeliveryAttempt(row)
        first.start()
        apply_whatsapp_status({
            "id": "wamid.first", "status": "failed", "recipient_id": row.recipient.lstrip("+"),
            "biz_opaque_callback_data": f"capture:{row.pk}:first",
        })
        row.refresh_from_db()
        retry_capture_delivery(row)
        row.provider_id = ""
        row.attachment = {**row.attachment, "send_token": "second"}
        DeliveryAttempt(row).start()
        assert first.finish("sent", provider_id="wamid.first") == 0
        apply_whatsapp_status({
            "id": "wamid.second", "status": "delivered", "recipient_id": row.recipient.lstrip("+"),
            "biz_opaque_callback_data": f"capture:{row.pk}:second",
        })
        row.refresh_from_db()
        assert (row.attempts, row.status, row.provider_id) == (2, "delivered", "wamid.second")


def test_acceptance_supersedes_pending_invitation(owner, settings):
    settings.DEBUG, settings.PHONE_VERIFICATION_SIMULATED = True, True
    capture, _ = approved(owner)
    row = whatsapp_row(capture)
    accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    deliver(row.pk)
    row.refresh_from_db()
    assert row.status == "superseded"


def test_renewal_invalidates_old_whatsapp_and_retry(owner, settings):
    settings.DEBUG, settings.PHONE_VERIFICATION_SIMULATED = True, True
    capture, staff = approved(owner)
    old = whatsapp_row(capture)
    capture = review(capture.pk, staff, {"action": "renew", "revision": capture.revision})
    old.refresh_from_db()
    assert old.status == "superseded"
    assert capture.deliveries.filter(channel="whatsapp", attachment__notice="approval").count() == 2
    old.status = "failed"
    old.save()
    with pytest.raises(ValueError, match="ya no corresponde"):
        review(
            capture.pk,
            staff,
            {"action": "retry_delivery", "revision": capture.revision, "delivery_id": old.pk},
        )


def test_each_publication_transition_notifies_once_through_both_entries(owner, settings):
    settings.DEBUG, settings.PHONE_VERIFICATION_SIMULATED = True, True
    capture, staff = approved(owner)
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    capture = review(capture.pk, staff, {"action": "publish", "revision": capture.revision})
    rows = capture.deliveries.filter(attachment__notice="published")
    assert rows.count() == 2 and set(rows.values_list("channel", flat=True)) == {
        "email",
        "whatsapp",
    }
    set_publication(capture.property_id, False)
    set_publication(capture.property_id, True)
    assert rows.count() == 4
    for row in rows:
        deliver(row.pk)
    assert set(rows.filter(channel="whatsapp").values_list("status", flat=True)) == {"simulated"}
    assert len(mail.outbox) == 2
    capture.refresh_from_db()
    capture = review(capture.pk, staff, {"action": "renew", "revision": capture.revision})
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    set_publication(capture.property_id, True)
    assert capture.deliveries.filter(attachment__notice="published").count() == 6


def test_unpublished_property_does_not_send_obsolete_notice(owner, settings):
    settings.DEBUG, settings.PHONE_VERIFICATION_SIMULATED = True, True
    capture, _ = approved(owner)
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    set_publication(capture.property_id, True)
    set_publication(capture.property_id, False)
    for row in capture.deliveries.filter(attachment__notice="published"):
        deliver(row.pk)
        row.refresh_from_db()
        assert row.status == "superseded"
    assert not mail.outbox


def test_enabling_poc_before_delivery_still_prevents_real_send(owner, settings, monkeypatch):
    configure(settings)
    capture, _ = approved(owner)
    row = whatsapp_row(capture)
    assert not row.attachment["simulated"]
    settings.DEBUG, settings.PHONE_VERIFICATION_SIMULATED = True, True
    monkeypatch.setattr("worker.owner_whatsapp.send", lambda *a, **k: pytest.fail("POC cannot send"))
    deliver(row.pk)
    row.refresh_from_db()
    assert row.status == "simulated" and row.attachment["simulated"]


def test_sync_accepts_only_configured_owner_url_shape_and_excludes_followup_usage(owner, settings):
    from worker.owner_whatsapp import supports
    from worker.whatsapp import sync_templates
    settings.PUBLIC_BASE_URL = "https://maia.example.test"
    configure(settings)
    components = [
        {"type":"BODY","text":"Tu propiedad {{1}} fue aprobada."},
        {"type":"BUTTONS","buttons":[{"type":"URL","text":"Revisar acuerdo","url":settings.PUBLIC_BASE_URL+"/propietarios?capture={{1}}"}]},
    ]
    assert supports("owner_approval",components)
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200,json={"data":[{"name":"owner_approval","language":"es_MX","status":"APPROVED","components":components}]}))) as client:
        settings.WHATSAPP_BUSINESS_ACCOUNT_ID = "test-business"
        sync_templates(client=client)
    assert WhatsAppTemplate.objects.get(name="owner_approval").status == "APPROVED"
    components[1]["buttons"][0]["url"] = "https://wrong.example.test/{{1}}"
    assert not supports("owner_approval",components)
