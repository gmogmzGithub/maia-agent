"""Telegram delivery. A send with an uncertain result is never blindly retried."""

import logging

from datalayer.deliveries import DeliveryAttempt
from datalayer.models import Notification
from datalayer.team_notices import claim_conversation as claim_notification
from worker.telegram_transport import send

logger = logging.getLogger(__name__)


def finish_notification(notification_id, status, error_code="", message_id=""):
    DeliveryAttempt(Notification(pk=notification_id)).finish(status, error_code, message_id)
    logger.info(
        "telegram_delivery notification=%s status=%s error=%s", notification_id, status, error_code
    )


def deliver_notification(notification_id, client=None):
    payload = claim_notification(notification_id)
    if payload is None:
        return
    status, error, receipt = send(payload, client=client)
    finish_notification(notification_id, status, error, receipt)
