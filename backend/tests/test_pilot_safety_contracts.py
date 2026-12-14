import pytest
from django.core.exceptions import ValidationError

from datalayer.followup_pilot import accelerate_pilot, start_pilot
from datalayer.followups import DAYS
from tests.test_followups import attempt  # noqa: F401
from tests.test_followups import pilot as pilot
from tests.test_followups import setup as setup

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "change", ["sender", "other_open_cycle", "wrong_retry", "paused", "templates", "retry_normal"]
)
def test_pilot_commands_never_replace_another_intention_or_infer_permission(pilot, change):
    conv, cycle, templates, now = pilot
    kwargs = {}
    if change == "sender":
        conv.whatsapp_sender = "523312345679"
        conv.save()
    elif change == "other_open_cycle":
        cycle.pilot = {}
        cycle.save()
    elif change == "wrong_retry":
        kwargs["retry_cycle_id"] = 99999
    else:
        cycle.closed_at = now
        cycle.save()
        if change == "paused":
            conv.automation_paused = True
            conv.save()
        if change == "templates":
            for template in templates:
                template.status = "REJECTED"
                template.save()
        if change == "retry_normal":
            kwargs["retry_cycle_id"] = conv.prospect.followup_cycles.exclude(pk=cycle.pk).first().pk
    with pytest.raises(ValidationError):
        start_pilot(conv.prospect.phone, **kwargs)


@pytest.mark.parametrize("change", ["closed", "recipient", "complete"])
def test_acceleration_requires_active_permission_same_recipient_and_unexecuted_attempts(
    pilot, change
):
    conv, cycle, templates, now = pilot
    if change == "closed":
        cycle.closed_at = now
        cycle.save()
    elif change == "recipient":
        cycle.pilot = {**cycle.pilot, "recipient": "+523312345679"}
        cycle.save()
    else:
        for day in DAYS:
            row = attempt(cycle, day)
            row.status = "read"
            row.save()
    with pytest.raises(ValidationError):
        accelerate_pilot(cycle.pk)
