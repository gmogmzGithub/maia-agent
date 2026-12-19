"""Queue policy; the caller's database transaction also commits the queued job."""

from datetime import timedelta

from asgiref.sync import async_to_sync
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from procrastinate import exceptions
from procrastinate.contrib.django.django_connector import DjangoConnector
from procrastinate.contrib.django.models import ProcrastinateJob
from procrastinate.jobs import JobDeferrer, Status
from procrastinate.manager import JobManager

_django_jobs = JobManager(DjangoConnector())


def interrupted_jobs(task_name, now):
    return (
        ProcrastinateJob.objects.filter(task_name=task_name, status="doing")
        .filter(Q(worker__isnull=True) | Q(worker__last_heartbeat__lt=now - timedelta(seconds=30)))
        .select_for_update(of=("self",), skip_locked=True)
        .order_by("pk")
    )


def retire_job(job_id):
    async_to_sync(_django_jobs.finish_job_by_id_async)(job_id, status=Status.FAILED, delete_job=False)


def running_job(job_id):
    return job_id is None or ProcrastinateJob.objects.filter(pk=job_id, status="doing").exists()


def _configure(task, **options):
    # The worker replaces the app connector with a pool. Business writes and the
    # jobs they create must still share Django's connection in that process.
    return JobDeferrer(_django_jobs, task.configure(**options).job)


def enqueue_capture_delivery(delivery_id):
    from worker.tasks import deliver_capture_message

    _configure(deliver_capture_message).defer(delivery_id=delivery_id)


def enqueue_capture_file_removal(name):
    from worker.tasks import remove_capture_file

    _configure(remove_capture_file).defer(name=name)


@transaction.atomic
def recover_capture_file_removals():
    for job in interrupted_jobs("remove_capture_file", timezone.now()):
        retire_job(job.pk)
        enqueue_capture_file_removal(job.args["name"])


def enqueue_publication(capture_id):
    from worker.tasks import publish_authorized_capture

    _configure(publish_authorized_capture).defer(capture_id=str(capture_id))


@transaction.atomic
def recover_publications():
    from datalayer.models import Capture
    from datalayer.publication_authorization import awaiting_worker

    for job in interrupted_jobs("publish_authorized_capture", timezone.now()):
        capture = Capture.objects.select_for_update(no_key=True).filter(pk=job.args["capture_id"]).first()
        retire_job(job.pk)
        if capture and capture.status == "accepted" and awaiting_worker(capture):
            enqueue_publication(capture.pk)


def enqueue_conversation(conversation_id):
    from worker.tasks import attend_conversation

    try:
        # A savepoint lets an existing queued job absorb another incoming message.
        with transaction.atomic():
            _configure(
                attend_conversation,
                priority=10,
                lock=f"conversation:{conversation_id}",
                queueing_lock=f"conversation:{conversation_id}",
                schedule_at=timezone.now() + timedelta(seconds=3),
            ).defer(conversation_id=str(conversation_id))
    except exceptions.AlreadyEnqueued:
        pass


@transaction.atomic
def recover_conversations():
    from datalayer.models import Conversation
    from datalayer.turns import interrupt_turn

    for job in interrupted_jobs("attend_conversation", timezone.now()):
        conversation = Conversation.objects.select_for_update(no_key=True).filter(
            pk=job.args["conversation_id"],
        ).first()
        retire_job(job.pk)
        if conversation and interrupt_turn(conversation):
            enqueue_conversation(conversation.pk)


def enqueue_easybroker(run_id, *, at=None):
    from worker.tasks import sync_easybroker

    try:
        with transaction.atomic():
            _configure(
                sync_easybroker,
                lock="easybroker-global", queueing_lock=f"easybroker:{run_id}",
                priority=-20, schedule_at=at or timezone.now(),
            ).defer(run_id=str(run_id))
    except exceptions.AlreadyEnqueued:
        pass


def enqueue_followup(attempt_id):
    from worker.tasks import process_followup

    try:
        with transaction.atomic():
            _configure(
                process_followup,
                lock="followup-global", queueing_lock=f"followup:{attempt_id}", priority=-10
            ).defer(attempt_id=attempt_id)
    except exceptions.AlreadyEnqueued:
        pass


def enqueue_whatsapp_event(event_id):
    from worker.tasks import process_whatsapp_event

    try:
        with transaction.atomic():
            _configure(
                process_whatsapp_event,
                lock=f"wa-event:{event_id}", queueing_lock=f"wa-event:{event_id}", priority=20
            ).defer(event_id=event_id)
    except exceptions.AlreadyEnqueued:
        pass


def enqueue_whatsapp_delivery(delivery_id):
    from worker.tasks import send_whatsapp

    try:
        with transaction.atomic():
            _configure(
                send_whatsapp,
                lock=f"wa-delivery:{delivery_id}",
                queueing_lock=f"wa-delivery:{delivery_id}",
                priority=10,
            ).defer(delivery_id=str(delivery_id))
    except exceptions.AlreadyEnqueued:
        pass


def enqueue_notification(notification_id):
    from worker.tasks import deliver_telegram_notification

    try:
        with transaction.atomic():
            _configure(
                deliver_telegram_notification,
                lock=f"notification:{notification_id}",
                queueing_lock=f"notification:{notification_id}",
            ).defer(notification_id=notification_id)
    except exceptions.AlreadyEnqueued:
        pass


def enqueue_appointment(operation_id):
    from worker.tasks import process_appointment

    try:
        with transaction.atomic():
            _configure(
                process_appointment,
                lock=f"visit-op:{operation_id}", queueing_lock=f"visit-op:{operation_id}"
            ).defer(operation_id=str(operation_id))
    except exceptions.AlreadyEnqueued:
        pass


def enqueue_inspection(appointment_id):
    from worker.tasks import inspect_appointment

    try:
        with transaction.atomic():
            _configure(
                inspect_appointment,
                lock=f"visit:{appointment_id}", queueing_lock=f"inspect:{appointment_id}"
            ).defer(appointment_id=str(appointment_id))
    except exceptions.AlreadyEnqueued:
        pass
