"""Authorized memory reads. No model formatting, execution records or business writes."""

import re

from datalayer.models import Conversation
from datalayer.phone_verification import contact_verified
from datalayer.public_inventory import public_titles_mentioned


def referenced_properties(history, displayed_orders):
    """Use only the prospect's recent references, never an assistant suggestion."""
    user_messages = 0
    for position in range(len(history) - 1, -1, -1):
        message = history[position]
        if message["role"] != "user":
            continue
        if user_messages == 4:
            break
        user_messages += 1
        if message["properties"]:
            return message["properties"], False
        matches = public_titles_mentioned(message["text"])
        if matches:
            return matches, False
        ordinal = re.search(
            r"\b(?:la|el) (primer[oa]?|segund[oa]|tercer[oa]?)(?="
            r"\s+(?:opci[oó]n|casa|ficha|departamento|inmueble)\b|\s*[.,!?]|\s*$)",
            message["text"].casefold(),
        )
        if ordinal:
            source = next((i for i in range(position - 1, -1, -1) if displayed_orders[i]), None)
            index = {"pri": 0, "seg": 1, "ter": 2}[ordinal.group(1)[:3]]
            if source is None or index >= len(displayed_orders[source]):
                return [], True
            property_id = displayed_orders[source][index]
            match = [card for card in history[source]["properties"] if card["id"] == property_id]
            return match, not match
    return [], False


def displayed_property_order(message):
    if message.role != "assistant" or message.display_kind == "hidden":
        return []
    if message.presentation is None:
        return [card["id"] for card in message.properties[:3]]
    saved_ids = {card["id"] for card in message.properties}
    return [
        property_id
        for block in message.presentation if block.get("kind") == "properties"
        for property_id in [value for value in block.get("property_ids", []) if value in saved_ids][:3]
    ]


def visible_messages(conversation):
    from datalayer.conversation_analytics import unexpired

    return unexpired(conversation.messages).exclude(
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


def property_to_show_again(conversation, latest, previous):
    if (
        conversation.channel != "website" or not latest or not previous or previous.is_error
        or latest.kind != "text" or not re.fullmatch(r"a\s+ver", latest.text.strip(" .,!¿?¡").casefold())
        or conversation.revision != conversation.answered_revision + 1
        or (previous.continuity or {}).get("pending")
    ):
        return None
    shown = displayed_property_order(previous)
    if shown:
        return shown[0] if len(shown) == 1 else None
    revision = (previous.continuity or {}).get("revision")
    if revision != conversation.answered_revision:
        return None
    events = conversation.executions.filter(
        revision=revision, purpose="conversation", status="completed",
    ).order_by("-pk").values_list("tool_events", flat=True).first() or []
    ids = next((
        event.get("property_ids", []) for event in reversed(events)
        if event.get("tool") == "search_properties" and event.get("outcome") == "ok"
    ), [])
    return ids[0] if len(ids) == 1 else None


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
    history_messages = [message for message in messages if not message.is_error]
    history = [
        {"role": message.role, "text": public["text"],
         "properties": [{key: card.get(key) for key in ("id", "reference", "title")}
                        for card in public["properties"]]}
        for message in history_messages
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
    references, selection_needed = referenced_properties(
        history, [displayed_property_order(message) for message in history_messages],
    )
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
        "referenced_properties": references,
        "property_to_show_again": property_to_show_again(conversation, latest, previous),
        "property_selection_needed": selection_needed,
        "name_requested": conversation.name_requested,
        "criteria": conversation.criteria,
        "location_region": conversation.location_region or None,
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
