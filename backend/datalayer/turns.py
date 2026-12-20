"""Short turn transactions: acquire a snapshot, then atomically publish a reply."""

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from datalayer.errors import Superseded
from datalayer.memory import read_memory
from datalayer.models import Conversation, Message
from datalayer.prospects import is_paused
from llm_ops.executions import finish_execution, log_execution, start_execution


async def pending_turn_delay(conversation_id):
    conversation = await Conversation.objects.aget(pk=conversation_id)
    latest = await conversation.messages.filter(role="user").alast()
    if not latest or not conversation.pending_since:
        return 0
    quiet_until = latest.created_at.timestamp() + 3
    ceiling = conversation.pending_since.timestamp() + 10
    return min(quiet_until, ceiling) - timezone.now().timestamp()


def load_turn(conversation_id, *, job_id=None):
    from worker.dispatch import running_job

    with transaction.atomic():
        conversation = Conversation.objects.select_for_update(no_key=True).get(pk=conversation_id)
        if (
            conversation.revision <= conversation.answered_revision
            or is_paused(conversation)
            or not running_job(job_id)
        ):
            return None
        snapshot = read_memory(conversation)
        execution = start_execution(
            conversation=conversation,
            revision=conversation.revision,
            model=settings.ANTHROPIC_MODEL,
        )
        return {**snapshot, "execution_id": execution.pk}


def require_active_turn(conversation, revision, execution_id=None):
    if conversation.revision != revision or is_paused(conversation) or (
        execution_id is not None and not conversation.executions.filter(
            pk=execution_id, status="running",
        ).exists()
    ):
        raise Superseded


def interrupt_turn(conversation):
    """Close the recovered execution while the caller holds the conversation lock."""
    interrupted = conversation.executions.filter(purpose="conversation", status="running")
    current = interrupted.filter(revision=conversation.revision).exists()
    interrupted.update(status="failed", error_code="worker_interrupted")
    if conversation.revision <= conversation.answered_revision or is_paused(conversation):
        return False
    if not current:
        return True
    message = Message.objects.create(
        conversation=conversation, role="assistant", is_error=True,
        text="Se interrumpió mi respuesta. Puedes enviarme otro mensaje para continuar.",
    )
    conversation.answered_revision = conversation.revision
    conversation.pending_since = None
    conversation.save(update_fields=["answered_revision", "pending_since", "updated_at"])
    if conversation.channel == "whatsapp":
        from datalayer.whatsapp import queue_reply

        queue_reply(conversation, message)
    return False


def finish_turn(
    conversation_id,
    turn,
    text,
    cards,
    status,
    usage,
    elapsed_ms,
    events,
    error_code="",
    *,
    reply=None,
):
    with transaction.atomic():
        conversation = Conversation.objects.select_for_update(no_key=True).get(pk=conversation_id)
        if not conversation.executions.filter(pk=turn["execution_id"], status="running").exists():
            return
        if (
            conversation.revision != turn["revision"]
            or conversation.answered_revision >= turn["revision"]
            or is_paused(conversation)
        ):
            status = "superseded"
        else:
            from datalayer.public_history import accept_reply

            accepted = accept_reply(conversation, turn, text, cards, reply)
            if accepted.validation_failed:
                events.append({"tool": "reply_validation", "outcome": "state_changed"})
            message = Message.objects.create(
                conversation=conversation,
                role="assistant",
                is_error=status == "failed",
                **accepted.message_fields,
            )
            if status == "completed" and not accepted.validation_failed and (
                turn.get("visit_options") or turn.get("offered_proposal")
            ):
                from datalayer.visit_followup import record_options

                record_options(conversation, message, turn.get("visit_options", {}), turn.get("offered_proposal"))
            conversation.answered_revision = turn["revision"]
            conversation.pending_since = None
            conversation.save(update_fields=["answered_revision", "pending_since", "updated_at"])
            if conversation.channel == "whatsapp":
                from datalayer.whatsapp import queue_reply

                queue_reply(conversation, message)
        finish_execution(turn["execution_id"], status, usage, elapsed_ms, events, error_code)
    log_execution(conversation_id, turn["execution_id"], status, usage, elapsed_ms, error_code)
