
import httpx
import pytest

from datalayer.deliveries import audience, delivery, retry_capture_delivery
from datalayer.models import CaptureDelivery
from datalayer.team_notices import capture_notice
from tests.test_capture import approved  # noqa: F401
from tests.test_capture import owner as owner
from tests.test_capture_mail import resend_settings as resend_settings  # noqa: F401
from worker.capture_delivery import deliver
from worker.telegram_transport import send

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "channel,metadata,expected",
    [
        ("email", {}, "account"),
        ("telegram", {}, "team"),
        ("email", {"kind": "owner_notice"}, "owner"),
        ("email", {"kind": "capture_contract"}, "owner"),
    ],
)
def test_legacy_delivery_audience_is_preserved_without_rewriting_stored_metadata(
    channel, metadata, expected
):
    row = CaptureDelivery.objects.create(
        channel=channel,
        event_key="legacy",
        recipient="example",
        subject="Aviso",
        body="Texto",
        attachment=metadata,
    )
    assert audience(row) == expected
    row.refresh_from_db()
    assert row.attachment == metadata


def test_retry_team_and_account_notice_keeps_purpose_specific_destination(owner):
    capture, _ = approved(owner)
    row = capture_notice(capture, "Exclusividad aceptada")
    row.status = "blocked"
    row.save()
    retry_capture_delivery(row)
    assert row.status == "pending" and row.recipient == capture.advisor.telegram_chat_id
    row = delivery(
        "email", "account:test", "fixed-account@example.test", "Cuenta", "Mensaje", capture
    )
    row.status = "failed"
    row.save()
    retry_capture_delivery(row)
    assert row.recipient == "fixed-account@example.test"


@pytest.mark.parametrize(
    "channel,metadata,error",
    [
        ("fax", {}, "unsupported_channel"),
        ("whatsapp", {}, "unsupported_whatsapp_notice"),
        ("email", {"kind": "owner_notice", "notice": "unknown"}, "notice_no_longer_current"),
    ],
)
def test_unrecognized_channel_or_obsolete_owner_invitation_never_calls_provider(
    owner, channel, metadata, error
):
    capture, _ = approved(owner)
    row = delivery(
        channel, "unsupported", owner.email, "Aviso", "Texto", capture, attachment=metadata
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: pytest.fail("Must not send"))
    ) as client:
        deliver(row.pk, client)
    row.refresh_from_db()
    assert row.error_code == error and row.attempts == 0


def test_obsolete_team_invitation_is_superseded_instead_of_sent(owner):
    capture, _ = approved(owner)
    row = capture.deliveries.get(channel="telegram", attachment__action="Captación aprobada")
    capture.revision += 1
    capture.save()
    deliver(row.pk)
    row.refresh_from_db()
    assert row.status == "superseded" and row.attempts == 0


@pytest.mark.parametrize(
    "response,expected",
    [({"ok": False, "error_code": 400}, "failed"), ({"ok": True, "result": {}}, "uncertain")],
)
def test_telegram_rejection_and_missing_receipt_are_distinct(settings, response, expected):
    settings.TELEGRAM_BOT_TOKEN = "test"

    def transport(request):
        return httpx.Response(
            200,
            json={"ok": True, "result": {"id": 1, "type": "private"}}
            if request.url.path.endswith("getChat")
            else response,
        )

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        assert send({"chat_id": "1", "text": "Mensaje"}, client=client)[0] == expected


@pytest.mark.parametrize("failure", ["missing_receipt", "connection"])
def test_resend_without_a_receipt_does_not_report_sent(owner, resend_settings, failure):
    row = delivery("email", "receipt-test", owner.email, "Aviso", "Texto")

    def transport(request):
        if failure == "connection":
            raise httpx.ConnectError("not transmitted")
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        deliver(row.pk, client)
    row.refresh_from_db()
    assert row.status == ("failed" if failure == "connection" else "uncertain")
    assert row.provider_id == ""
