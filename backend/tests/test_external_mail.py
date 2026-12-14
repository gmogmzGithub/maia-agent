"""A provider response is evidence only when it contains a usable receipt."""

import httpx
import pytest
from django.test import Client

from tests.test_capture import approved
from tests.test_capture import owner as owner
from tests.test_capture_mail import resend_settings as resend_settings  # noqa: F401
from worker.capture_delivery import deliver

pytestmark = pytest.mark.django_db(transaction=True)


def test_whitespace_email_receipt_is_uncertain_not_successful(owner, resend_settings):
    capture, staff = approved(owner)
    row = capture.deliveries.get(channel="email", attachment__kind="capture_contract")
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"id": "   "}))
    ) as client:
        deliver(row.pk, client)
    browser = Client()
    browser.force_login(staff)
    response = browser.get(f"/api/crm/captures/{capture.pk}")
    assert response.status_code == 200
    result = next(d for d in response.json()["deliveries"] if d["id"] == row.pk)
    assert result["status"] == "uncertain"
    assert result["provider_id"] == ""
    assert not result["can_retry"]
