from datetime import datetime, timedelta

from django.utils import timezone

from datalayer.access import scope
from datalayer.models import Conversation, UnconfirmedVisit


def next_workday(instant):
    due = timezone.localtime(instant) + timedelta(days=1)
    while due.weekday() >= 5:
        due += timedelta(days=1)
    return due


def record_options(conversation, message, offers, proposal=None):
    if proposal and any(
        block.get("proposal_id") == proposal["id"] for block in message.presentation or []
    ):
        offers = {**offers, proposal["property_id"]: [{"start": proposal["start"], "end": proposal["end"]}]}

    due = next_workday(message.created_at)
    for offer_id, options in offers.items():
        UnconfirmedVisit.objects.update_or_create(
            conversation=conversation,
            property_id=offer_id,
            defaults={
                "message": message,
                "options": options,
                "due_at": due,
                "reviewed_at": None,
                "reviewer": None,
                "outcome": "",
            },
        )


def pending_visits(actor, now):
    conversations = scope(Conversation.objects.all(), actor, "conversation")
    rows = UnconfirmedVisit.objects.filter(
        due_at__lte=now, reviewed_at__isnull=True, conversation__in=conversations
    )
    for row in rows.select_related(
        "property", "conversation__advisor", "conversation__prospect__advisor"
    ):
        conversation = row.conversation
        prospect = conversation.prospect
        advisor = prospect.advisor if prospect else conversation.advisor
        permission = bool(
            conversation.followup_permission and prospect and not prospect.contact_opted_out
        )
        slots = ", ".join(
            timezone.localtime(datetime.fromisoformat(item["start"])).strftime("%d/%m %H:%M")
            for item in row.options
        )
        yield (
            row,
            advisor.name if advisor else "",
            (
                f"Visita sin confirmar. Horarios de Guadalajara: {slots}. "
                f"Permiso de seguimiento: {'sí' if permission else 'no'}."
            ),
        )
