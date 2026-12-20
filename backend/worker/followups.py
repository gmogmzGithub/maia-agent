"""Run the model and WhatsApp adapters outside follow-up transactions."""

from datalayer.followups import FollowupDraft, claim_attempt, fail_generation, prepare_delivery
from harness.followups import select_template


def process(attempt_id, *, model=None, transport=None):
    from worker.whatsapp import deliver

    work = claim_attempt(attempt_id)
    if work is None:
        return
    if not isinstance(work, FollowupDraft):
        deliver(work, client=transport)
        return
    try:
        selected = select_template(work.data, work.options, work.execution, client=model)
    except Exception:
        fail_generation(attempt_id)
        return
    delivery_id = prepare_delivery(attempt_id, selected)
    if delivery_id is not None:
        deliver(delivery_id, client=transport)
