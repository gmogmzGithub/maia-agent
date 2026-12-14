"""Durable, idempotent message preparation; network I/O belongs to the worker."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from datalayer.models import CaptureDelivery, Notification

INCIDENT_STATUSES = frozenset(
    {"failed", "blocked", "uncertain", "bounced", "complained", "suppressed"}
)


class DeliveryAttempt:
    """Shared durable lifecycle over the existing records, without merging their tables.

    Call start only while holding the record's row lock. Receipts may arrive before
    finish; a late HTTP result must never overwrite those provider facts.
    """

    def __init__(self, row):
        self.row = row

    def start(self):
        self.row.status = "sending"
        self.row.error_code = ""
        self.row.attempts += 1
        self.row.save()

    def finish(self, status, error="", provider_id=""):
        receipt = "telegram_message_id" if isinstance(self.row, Notification) else "provider_id"
        return (
            type(self.row)
            .objects.filter(pk=self.row.pk, status="sending")
            .update(
                status=status,
                error_code=error,
                updated_at=timezone.now(),
                **{receipt: str(provider_id)},
            )
        )

    @classmethod
    def recover_interrupted(cls, *, now=None):
        now = now or timezone.now()
        # No network activity and no automatic replay of a possibly accepted send.
        return sum(
            model.objects.filter(
                status="sending", updated_at__lt=now - timedelta(minutes=10)
            ).update(status="uncertain", error_code="interrupted_send", updated_at=now)
            for model in (CaptureDelivery, Notification)
        )


def audience(row):
    if isinstance(row, Notification):
        return "team"
    explicit = row.attachment.get("audience")
    if explicit:
        return explicit
    # Historical records retain their interpretation without rewriting stored facts.
    if row.attachment.get("kind") in {"owner_notice", "capture_contract"}:
        return "owner"
    return "team" if row.channel == "telegram" else "account"


def current(row):
    if isinstance(row, CaptureDelivery) and row.attachment.get("kind") in {
        "owner_notice",
        "capture_contract",
    }:
        from datalayer.capture_approval import approval_matches
        from datalayer.owner_notices import current

        return (
            approval_matches(row.capture, row.attachment)
            if row.attachment.get("kind") == "capture_contract"
            else current(row.capture, row.attachment)
        )
    if isinstance(row, CaptureDelivery) and row.attachment.get("kind") == "team_notice":
        from datalayer.team_notices import current_capture_notice

        return current_capture_notice(row)
    return True


def incident(row):
    return row.status in INCIDENT_STATUSES and current(row)


def can_retry(row):
    if not current(row):
        return False
    if isinstance(row, Notification):
        return row.status in {"failed", "blocked"}
    if row.channel == "email" and row.status == "stored":
        from datalayer.capture_mail import configuration

        return configuration()["ready"]
    return row.status in {"failed", "blocked"} and not (
        row.channel == "email" and row.error_code.startswith("webhook_")
    )


def retry_capture_delivery(row):
    """Called under the capture and delivery locks by the authorized domain command."""
    if not current(row):
        if row.attachment.get("kind") == "capture_contract":
            raise ValueError("La aprobación cambió. No se reenviará un contrato anterior.")
        raise ValueError("Este aviso ya no corresponde al estado actual de la propiedad.")
    if not can_retry(row):
        raise ValueError(
            "Este aviso no admite reenvío. Revisa su resultado y la configuración del canal."
        )
    from worker.tasks import deliver_capture_message

    if audience(row) == "owner":
        row.recipient = (
            row.capture.owner.email if row.channel == "email" else row.capture.owner.phone
        )
    elif audience(row) == "team" and row.channel == "telegram":
        row.recipient = row.capture.advisor.telegram_chat_id if row.capture.advisor else ""
    row.status, row.error_code = "pending", ""
    row.save()
    deliver_capture_message.defer(delivery_id=row.pk)
    return row


@transaction.atomic
def delivery(channel, key, recipient, subject, body, capture=None, attachment=None):
    from worker.tasks import deliver_capture_message

    metadata = dict(attachment or {})
    metadata.setdefault(
        "audience",
        "owner"
        if metadata.get("kind") in {"owner_notice", "capture_contract"}
        else "team"
        if channel == "telegram"
        else "account",
    )
    row, created = CaptureDelivery.objects.get_or_create(
        event_key=key,
        defaults={
            "channel": channel,
            "recipient": recipient,
            "subject": subject,
            "body": body,
            "capture": capture,
            "attachment": metadata,
        },
    )
    if created:
        deliver_capture_message.defer(delivery_id=row.pk)
    return row
