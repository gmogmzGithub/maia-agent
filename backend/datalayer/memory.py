"""Authorized memory reads. No model formatting, execution records or business writes."""

from datalayer.models import Conversation
from datalayer.phone_verification import contact_verified


def visible_messages(conversation):
    return conversation.messages.exclude(
        whatsappdelivery__status__in=[
            "queued",
            "sending",
            "blocked",
            "failed",
            "uncertain",
            "skipped",
        ]
    )



def latest_reply(conversation):
    return visible_messages(conversation).filter(role="assistant").last()


def read_memory(conversation):
    """Read under the caller's turn lock; preserve channel and session scope."""
    from datalayer.public_history import conversation_sources, project_messages, versions

    messages = list(visible_messages(conversation))
    latest = conversation.messages.filter(role="user").last()
    previous = next((message for message in reversed(messages) if message.role == "assistant"), None)
    interest = latest if latest and latest.kind == "property_interest" else None
    projected = {m.pk: m for m in messages if not m.is_error}
    origin = None
    if conversation.channel == "whatsapp" and conversation.context_origin_id:
        origin = Conversation.objects.filter(
            pk=conversation.context_origin_id, prospect_id=conversation.prospect_id
        ).first()
    origin_messages = list(visible_messages(origin).filter(is_error=False)) if origin else []
    projected.update((message.pk, message) for message in origin_messages)
    for m in (previous, interest):
        if m is not None:
            projected[m.pk] = m
    projections = project_messages(projected.values())
    history = [
        {"role": message.role, "text": public["text"],
         "properties": [{key: card.get(key) for key in ("id", "reference", "title")}
                        for card in public["properties"]]}
        for message in messages if not message.is_error
        for public in [projections[message.pk]]
    ]
    from django.db.models import Q

    from datalayer.appointments import proposal_output
    from datalayer.booking_tools import pending_visit_proposal
    from datalayer.models import SearchIntent

    search = SearchIntent.objects.filter(
        Q(conversation_id=conversation.pk) | Q(conversation_id=conversation.context_origin_id),
        prospect_id=conversation.prospect_id,
    ).order_by("-started_at", "-pk").first()
    proposal = pending_visit_proposal(conversation.pk)
    shown_property_ids = sorted({
        card["id"]
        for message in messages if message.display_kind != "hidden"
        for card in message.properties if "id" in card
    })
    origin_sources = conversation_sources(origin) if origin else {}
    origin_history = (
        [{"role": m.role, "text": projections[m.pk]["text"]} for m in origin_messages]
        if origin else None
    )
    interest_cards = projections[interest.pk]["properties"] if interest else []
    return {
        "revision": conversation.revision,
        "public_sources": {**origin_sources, **conversation_sources(conversation), **versions([proposal.property_id] if proposal else [])},
        "search_attended": bool(search and search.resolved_at),
        "input_message_id": latest.pk if latest else None,
        "continuity": previous.continuity if previous and not projections[previous.pk]["changed"] else None,
        "visit_proposal": proposal_output(proposal) if proposal else None,
        "messages": history,
        "origin_history": origin_history,
        "shown_property_ids": shown_property_ids,
        "interest_action": interest_cards[0] if interest_cards else None,
        "name_requested": conversation.name_requested,
        "criteria": conversation.criteria,
        "contact_registered": contact_verified(conversation),
        "interest_expressed": conversation.interest_expressed,
        "contact_name": conversation.contact_name
        or (
            conversation.prospect.name
            if conversation.channel == "whatsapp" and conversation.prospect_id
            else ""
        ),
        "human_requested": conversation.human_requested,
        "pending_contact": bool(conversation.contact_candidate),
        "appointments": [
            {
                "id": str(a.pk),
                "property_id": a.property_id,
                "status": a.status,
                "start": a.start.isoformat(),
                "end": a.end.isoformat(),
            }
            for a in conversation.appointments.all()
        ],
        "channel": conversation.channel,
    }
