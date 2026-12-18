from procrastinate import RetryStrategy
from procrastinate.contrib.django import app


@app.task(name="sync_easybroker", queue="easybroker")
def sync_easybroker(run_id: str):
    from worker.easybroker import process

    process(run_id)


@app.periodic(cron="* * * * *")
@app.task(name="maintain_easybroker", queue="maintenance", queueing_lock="maintain-easybroker")
def maintain_easybroker(timestamp: int):
    from datalayer.easybroker.publication import expire_imports
    from datalayer.easybroker.sync import maintain

    expire_imports()
    maintain()


@app.periodic(cron="17 * * * *")
@app.task(
    name="maintain_google_locations", queue="maintenance", queueing_lock="maintain-google-locations"
)
def maintain_google_locations(timestamp: int):
    from datalayer.google_locations import maintain

    maintain()


@app.task(name="attend_conversation", queue="conversations")
async def attend_conversation(conversation_id: str):
    from harness.runtime import attend

    await attend(conversation_id)


@app.task(name="deliver_telegram_notification", queue="notifications")
def deliver_telegram_notification(notification_id: int):
    from worker.telegram import deliver_notification

    deliver_notification(notification_id)


@app.task(name="process_appointment", queue="appointments")
def process_appointment(operation_id: str):
    from worker.appointments import process

    process(operation_id)


@app.task(name="inspect_appointment", queue="appointments")
def inspect_appointment(appointment_id: str):
    from worker.appointments import inspect_appointment as inspect

    inspect(appointment_id)


@app.periodic(cron="* * * * *")
@app.task(name="maintain_appointments", queue="appointments", queueing_lock="maintain-appointments")
def maintain_appointments(timestamp: int):
    from worker.appointments import maintain

    maintain()


@app.periodic(cron="* * * * *")
@app.task(name="maintain_followups", queue="followups", queueing_lock="maintain-followups")
def maintain_followups(timestamp: int):
    from datalayer.followups import maintain
    from worker.whatsapp import recover

    maintain()
    recover()


@app.task(name="process_followup", queue="followups")
def process_followup(attempt_id: int):
    from worker.followups import process

    process(attempt_id)


@app.task(name="process_whatsapp_event", queue="whatsapp")
def process_whatsapp_event(event_id: int):
    from datalayer.whatsapp import process_event

    process_event(event_id)


@app.task(name="send_whatsapp", queue="whatsapp")
def send_whatsapp(delivery_id: str):
    from worker.whatsapp import deliver

    deliver(delivery_id)


@app.task(name="deliver_capture_message", queue="notifications")
def deliver_capture_message(delivery_id: int):
    from worker.capture_delivery import deliver

    deliver(delivery_id)


@app.periodic(cron="* * * * *")
@app.task(name="maintain_capture_videos", queue="maintenance", lock="capture-video-processing",
          queueing_lock="capture-video-queued")
def maintain_capture_videos(timestamp: int):
    from worker.capture_video import maintain

    maintain()


@app.periodic(cron="* * * * *")
@app.task(name="maintain_captures", queue="notifications", queueing_lock="maintain-captures")
def maintain_captures(timestamp: int):
    from datetime import timedelta

    from django.utils import timezone

    from datalayer.captures import expire
    from datalayer.deliveries import DeliveryAttempt
    from datalayer.models import AccountThrottle, Capture
    from datalayer.phone_verification import maintain as maintain_phone_verification
    from worker.capture_delivery import recover_stalled_jobs

    recover_stalled_jobs()
    maintain_phone_verification()
    for capture_id in Capture.objects.filter(status__in=["accepted", "published"]).values_list(
        "pk", flat=True
    ):
        expire(capture_id)
    DeliveryAttempt.recover_interrupted()
    AccountThrottle.objects.filter(started_at__lt=timezone.now() - timedelta(days=1)).delete()




@app.task(name="publish_authorized_capture", queue="notifications",
          retry=RetryStrategy(max_attempts=4, wait=10))
def publish_authorized_capture(capture_id: str):
    from django.db import transaction
    from django.utils import timezone

    from datalayer.models import Capture
    from datalayer.publication_authorization import publish
    try:
        publish(capture_id)
    except Exception:
        with transaction.atomic():
            row = Capture.objects.select_for_update().get(pk=capture_id)
            auth = row.publication_authorization
            if auth.get("state") in {"queued", "technical_error"}:
                attempts = auth.get("attempts", 0) + 1
                row.publication_authorization = {
                    **auth, "attempts": attempts,
                    "state": "failed" if attempts >= 4 else "technical_error",
                    "reason": "Fallaron los intentos automáticos. Revisa el expediente y publica manualmente." if attempts >= 4 else "No pudimos completar la publicación. Reintentaremos de forma segura.",
                    "failed_at": timezone.now().isoformat(),
                }
                row.save(update_fields=["publication_authorization"])
                if attempts in {1, 4}:
                    from datalayer.capture_events import record_change as record_capture
                    record_capture(row, None, "publication_failed" if attempts >= 4 else "publication_retrying")
        raise
