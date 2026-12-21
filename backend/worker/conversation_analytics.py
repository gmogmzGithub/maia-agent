"""Run independent maintenance work for conversation analytics."""

import logging

from botocore.exceptions import BotoCoreError, ClientError

from datalayer.conversation_archive import archive_pending
from datalayer.conversation_history import import_history
from datalayer.conversation_projection import project_pending
from datalayer.conversation_retention import expire_pending

logger = logging.getLogger(__name__)


def maintain():
    import_history()
    project_pending()
    try:
        archive_pending()
    except (ClientError, BotoCoreError):
        logger.warning("Conversation archive unavailable", exc_info=True)
    try:
        expire_pending()
    except (ClientError, BotoCoreError):
        logger.warning("Conversation retention could not remove archived objects", exc_info=True)
