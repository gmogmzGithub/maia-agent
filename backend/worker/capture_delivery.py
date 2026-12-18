"""Durable capture notifications, never retrying uncertain sends automatically."""

import logging
import uuid
from datetime import timedelta

import httpx
from django.conf import settings
from django.core.mail import EmailMultiAlternatives, send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from procrastinate.contrib.django.django_connector import DjangoConnector
from procrastinate.contrib.django.models import ProcrastinateJob
from procrastinate.manager import JobManager

from datalayer.capture_approval import approval_matches
from datalayer.capture_mail import apply_events, configuration
from datalayer.deliveries import DeliveryAttempt
from datalayer.models import CaptureDelivery
from worker.capture_email import email_html, send_resend

logger = logging.getLogger(__name__)


@transaction.atomic
def recover_stalled_jobs():
    """Retake interrupted capture jobs without replaying a claimed delivery."""
    now = timezone.now()
    cutoff = now - timedelta(seconds=30)
    jobs = ProcrastinateJob.objects.filter(task_name="deliver_capture_message", status="doing")
    stalled = jobs.select_for_update(of=("self",), skip_locked=True).filter(
        Q(worker__isnull=True) | Q(worker__last_heartbeat__lt=cutoff)
    )
    # Commit the delivery outcome and return the same job to the queue together.
    queue = JobManager(DjangoConnector())
    for job_id, args in stalled.values_list("pk", "args"):
        sending = CaptureDelivery.objects.select_for_update().filter(
            pk=args["delivery_id"], status="sending"
        )
        if sending.exists():
            # An authorized retry may now be sending this delivery on another worker.
            if jobs.filter(args=args, worker__last_heartbeat__gte=cutoff).exists():
                continue
            sending.update(status="uncertain", error_code="interrupted_send", updated_at=now)
        queue.retry_job_by_id(job_id, retry_at=now)


def deliver(delivery_id, client=None):
    with transaction.atomic():
        row = (
            CaptureDelivery.objects.select_for_update(of=("self",))
            .select_related("capture")
            .get(pk=delivery_id)
        )
        if row.status != "pending":
            return
        if row.attachment.get("kind") == "team_invitation":
            from datalayer.models import Advisor
            if not Advisor.objects.filter(pk=row.attachment.get("advisor_id"), invitation_nonce=row.attachment.get("nonce"), invitation_email=row.recipient, user__isnull=True).exists():
                row.status, row.error_code = "superseded", "invitation_no_longer_current"
                row.save()
                return
        if row.attachment.get("kind") == "team_notice":
            from datalayer.team_notices import current_capture_notice
            if not current_capture_notice(row):
                row.status, row.error_code = "superseded", "notice_no_longer_current"
                row.save()
                return
            # The current assignee receives an unsent operational alert, not its previous owner.
            row.recipient = row.capture.advisor.telegram_chat_id if row.capture.advisor else ""
        if row.attachment.get("kind") == "capture_contract":
            capture = row.capture
            if not approval_matches(capture, row.attachment):
                row.status, row.error_code = "superseded", "approval_no_longer_current"
                row.save()
                return
        if row.attachment.get("kind") == "owner_notice":
            from datalayer.owner_notices import current
            if not current(row.capture, row.attachment):
                row.status, row.error_code = "superseded", "notice_no_longer_current"
                row.save()
                return
        if row.channel == "whatsapp":
            if not row.capture_id or row.attachment.get("kind") != "owner_notice":
                row.status, row.error_code = "blocked", "unsupported_whatsapp_notice"
                row.save()
                return
            from datalayer.owner_notices import whatsapp_block
            from worker import owner_whatsapp
            reason = whatsapp_block(row)
            if reason:
                row.status, row.error_code = "blocked", reason
                row.save()
                return
            from datalayer.phone_verification import simulated
            if row.attachment.get("simulated") or simulated():
                row.attachment = {**row.attachment, "simulated": True}
                row.status, row.provider, row.error_code = "simulated", "simulation", ""
                row.save()
                return
            if not owner_whatsapp.configured(row.attachment.get("notice")):
                row.status, row.error_code = "blocked", "whatsapp_template_or_configuration_missing"
                row.save()
                return
            row.provider, row.provider_id = "meta", ""
            row.attachment = {**row.attachment, "send_token": uuid.uuid4().hex}
        elif row.channel not in {"email", "telegram"}:
            row.status, row.error_code = "blocked", "unsupported_channel"
            row.save()
            return
        if not row.recipient or (row.channel == "telegram" and not settings.TELEGRAM_BOT_TOKEN):
            row.status, row.error_code = "blocked", "recipient_or_provider_missing"
            row.save()
            return
        if row.channel == "email":
            config = configuration()
            if not config["local"] and not config["ready"]:
                row.status, row.error_code = "blocked", "email_configuration_missing"
                row.save()
                return
            row.provider = "resend" if settings.CAPTURE_EMAIL_PROVIDER == "resend" else "django"
            row.provider_id = ""
        if row.channel == "telegram":
            row.provider, row.provider_id = "telegram", ""
        DeliveryAttempt(row).start()
    status, error = "uncertain", "send_result_unknown"
    provider_id = ""
    try:
        if row.channel == "email":
            pdf = None
            if row.attachment.get("kind") == "capture_contract":
                from datalayer.capture_contract import contract_pdf

                try:
                    pdf = contract_pdf(row.attachment)
                except Exception:
                    CaptureDelivery.objects.filter(pk=row.pk, status="sending").update(
                        status="failed", error_code="attachment_generation_failed"
                    )
                    return
            if settings.CAPTURE_EMAIL_PROVIDER == "resend":
                result = send_resend(row, pdf, client=client)
                status, error, provider_id = result.status, result.error, result.provider_id
            elif pdf is not None:
                message = EmailMultiAlternatives(
                    row.subject, row.body, settings.DEFAULT_FROM_EMAIL, [row.recipient]
                )
                message.attach("acuerdo-exclusividad.pdf", pdf, "application/pdf")
                message.attach_alternative(email_html(row), "text/html")
                sent = message.send()
            else:
                sent = send_mail(
                    row.subject,
                    row.body,
                    settings.DEFAULT_FROM_EMAIL,
                    [row.recipient],
                    html_message=email_html(row),
                )
            if settings.CAPTURE_EMAIL_PROVIDER != "resend":
                status, error = ("sent", "") if sent == 1 else ("failed", "mail_rejected")
            if (
                settings.CAPTURE_EMAIL_PROVIDER != "resend"
                and sent == 1
                and settings.EMAIL_BACKEND == "django.core.mail.backends.filebased.EmailBackend"
            ):
                status = "stored"
        elif row.channel == "whatsapp":
            from worker.owner_whatsapp import send
            status, error, provider_id = send(row, client=client)
        elif row.channel == "telegram":
            from worker.telegram_transport import send
            status, error, provider_id = send({
                "chat_id": row.recipient,
                "text": row.subject + "\n" + row.body,
                "link_preview_options": {"is_disabled": True},
            }, client=client)
    except httpx.ConnectError:
        status, error = "failed", "connection_failed"
    except Exception as exc:
        # Provider exceptions may contain credential-bearing URLs. Log only the type.
        error = type(exc).__name__[:80]
    DeliveryAttempt(row).finish(status, error, provider_id)
    if row.provider == "resend":
        apply_events(row.pk)
    logger.info("capture_delivery id=%s status=%s error=%s", row.pk, status, error)
