"""Telegram delivery. A send with an uncertain result is never blindly retried."""

import logging

from datalayer.team_notices import claim_conversation as claim_notification
from worker.telegram_transport import send

logger = logging.getLogger(__name__)


def deliver_notification(notification_id, client=None):
    claimed = claim_notification(notification_id)
    if claimed is None:
        return
    attempt, payload = claimed
    status, error, receipt = send(payload, client=client)
    if attempt.finish(status, error, receipt):
        logger.info(
            "telegram_delivery notification=%s status=%s error=%s", notification_id, status, error
        )
