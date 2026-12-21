"""Capture changes commit their history and owner notices in one transaction.

Commercial state is changed explicitly by the caller; recording never withdraws an offer.
"""

from django.db import transaction

from datalayer.models import CaptureEvent, Property
from datalayer.property_records import capture_facts, record


@transaction.atomic
def record_change(capture, actor, action, reason=""):
    private = capture_facts(capture.data).model_dump(mode="json")
    safe = {
        key: capture.data.get(key)
        for key in (
            "operation",
            "kind",
            "subtype",
            "state",
            "municipality",
            "neighborhood",
            "price",
            "currency",
            "land_m2",
            "area_m2",
            "private_m2",
        )
    }
    safe["private_data"] = private
    milestone = CaptureEvent.objects.create(
        capture=capture,
        actor=actor,
        actor_email=actor.email if actor else "",
        action=action,
        summary=reason[:1000],
        snapshot=safe,
    )
    from datalayer.conversation_analytics import capture_fact

    capture_fact(milestone)
    if capture.property_id:
        offer = Property.objects.get(pk=capture.property_id)
        record(offer, actor, action, reason)
    from datalayer.notifications import capture_event

    capture_event(capture, milestone)
    return milestone
