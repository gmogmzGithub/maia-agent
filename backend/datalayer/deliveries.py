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
        self.number = row.attempts

    def start(self):
        self.row.status = "sending"
        self.row.error_code = ""
        self.row.attempts += 1
        self.row.save()
        self.number = self.row.attempts

    def finish(self, status, error="", provider_id=""):
        receipt = "telegram_message_id" if isinstance(self.row, Notification) else "provider_id"
        return (
            type(self.row)
            .objects.filter(pk=self.row.pk, status="sending", attempts=self.number)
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


def apply_whatsapp_status(item):
    from datalayer.whatsapp import canonical_number

    token = str(item.get("biz_opaque_callback_data", ""))
    rows = CaptureDelivery.objects.select_for_update().filter(channel="whatsapp", provider="meta")
    row = rows.filter(provider_id=item["id"]).first()
    if not row and token.startswith("capture:"):
        parts = token.split(":")
        if len(parts) == 3 and parts[1].isdigit():
            row = rows.filter(pk=int(parts[1]), attachment__send_token=parts[2]).first()
    if not row or row.status not in {"sending", "sent", "uncertain", "delivered", "read"}:
        return
    if token and token != f"capture:{row.pk}:{row.attachment.get('send_token')}":
        return
    if row.provider_id and row.provider_id != item["id"]:
        return
    if canonical_number(str(item.get("recipient_id", ""))) != canonical_number(
        row.recipient.lstrip("+")
    ):
        return
    status, rank = item.get("status"), {"sent": 1, "delivered": 2, "read": 3}
    if (
        rank.get(status, 0) > rank.get(row.status, 0)
        or status == "failed"
        and row.status not in {"delivered", "read"}
    ):
        row.status, row.provider_id = status, item["id"]
        row.error_code = "whatsapp_delivery_failed" if status == "failed" else ""
        row.save(update_fields=["status", "provider_id", "error_code", "updated_at"])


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


def _obsolescence(row):
    if not isinstance(row, CaptureDelivery):
        return ""
    kind = row.attachment.get("kind")
    if kind == "capture_contract":
        from datalayer.capture_approval import approval_matches

        return "" if approval_matches(row.capture, row.attachment) else "approval_no_longer_current"
    if kind == "owner_notice":
        from datalayer.owner_notices import current as current_owner_notice

        return "" if current_owner_notice(row.capture, row.attachment) else "notice_no_longer_current"
    if kind == "team_notice":
        from datalayer.team_notices import current_capture_notice

        return "" if current_capture_notice(row) else "notice_no_longer_current"
    return ""


def current(row):
    return not _obsolescence(row)


def _team_recipient(row):
    return row.capture.advisor.telegram_chat_id if row.capture.advisor else ""


def prepare_capture_delivery(row):
    """Revalidate a pending notice under its row lock before taking an attempt."""
    kind = row.attachment.get("kind")
    reason = _obsolescence(row)
    if kind == "team_invitation":
        from datalayer.models import Advisor

        if not Advisor.objects.filter(
            pk=row.attachment.get("advisor_id"), invitation_nonce=row.attachment.get("nonce"),
            invitation_email=row.recipient, user__isnull=True,
        ).exists():
            reason = "invitation_no_longer_current"
    if reason:
        row.status, row.error_code = "superseded", reason
        row.save()
        return False
    if kind == "team_notice":
        row.recipient = _team_recipient(row)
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
    from worker.dispatch import enqueue_capture_delivery

    if audience(row) == "owner":
        row.recipient = (
            row.capture.owner.email if row.channel == "email" else row.capture.owner.phone
        )
    elif audience(row) == "team" and row.channel == "telegram":
        row.recipient = _team_recipient(row)
    row.status, row.error_code = "pending", ""
    row.save()
    enqueue_capture_delivery(row.pk)
    return row


@transaction.atomic
def delivery(channel, key, recipient, subject, body, capture=None, attachment=None):
    from worker.dispatch import enqueue_capture_delivery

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
        enqueue_capture_delivery(row.pk)
    return row
