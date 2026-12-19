"""Reproject saved cards and suppress stale public assertions."""

from dataclasses import dataclass

from django.db import transaction
from django.db.models import Q

from datalayer.models import Property
from datalayer.public_inventory import project_cards as project_cards
from datalayer.public_inventory import public_inventory, versions

CHANGED = "La información de estas propiedades cambió. Consulta las opciones vigentes."


def message_fields(conversation, cards=(), *, observed=None):
    """Store references and their sources together, never imported image snapshots."""
    return {
        "properties": persist_cards(cards),
        "public_sources": {**sources_for(conversation, cards), **versions(observed or {})},
    }


@dataclass(frozen=True)
class AcceptedReply:
    message_fields: dict
    validation_failed: bool


def accept_reply(conversation, turn, text, cards, reply):
    """Accept the entire reply under the caller's conversation transaction.

    Offer locks remain held until the caller stores the accepted message. Text,
    presentation and continuity must all describe the same public revision.
    """
    from datalayer.replies import validate_reply
    from datalayer.schemas import ReplyProposal

    expected = {**turn.get("public_sources", {}), **turn.get("observed_public_sources", {})}
    list(
        Property.objects.select_for_update()
        .filter(pk__in=set(expected) | {str(c["id"]) for c in cards})
        .order_by("pk")
    )
    refreshed = project_cards(cards, skip_stale=False)
    changed = refreshed != cards or versions(expected) != expected
    if changed:
        text = "El inventario cambió mientras buscaba. ¿Revisamos las opciones de nuevo?"
        cards, reply = [], None
    else:
        cards = refreshed

    def neutral(message, purpose):
        return ReplyProposal.model_validate(
            {
                "blocks": [{"kind": "text", "text": message}],
                "continuity": {"purpose": purpose, "pending": None},
            }
        )

    if reply is None or not cards and any(b.property_ids for b in reply.blocks):
        reply = neutral(text, "continuar la atención")
    failed = False
    try:
        reply, text, cards = validate_reply(
            conversation.pk, turn["revision"], reply.model_dump(mode="json"), cards
        )
    except ValueError:
        text = "Los datos cambiaron mientras respondía. Revisemos tu solicitud de nuevo."
        cards, failed = [], True
        reply = neutral(text, "revisar datos actuales")
    return AcceptedReply(
        {
            "text": text,
            **message_fields(conversation, cards, observed=expected),
            "presentation": reply.model_dump(mode="json")["blocks"],
            "continuity": {
                "version": 1,
                **reply.continuity.model_dump(mode="json"),
                "revision": turn["revision"],
                "input_message_id": turn["input_message_id"],
            },
        },
        failed,
    )


def conversation_sources(conversation):
    message = (
        conversation.messages.exclude(public_sources={})
        .only("public_sources")
        .order_by("-pk")
        .first()
    )
    return versions(message.public_sources) if message else {}


def sources_for(conversation, cards=()):
    sources = conversation_sources(conversation)
    sources.update(versions([c["id"] for c in cards]))
    return sources


def persist_cards(cards):
    imported = set(
        Property.objects.filter(pk__in=[c["id"] for c in cards], origin="easybroker").values_list(
            "pk", flat=True
        )
    )
    return [
        {"id": c["id"], "public_revision": c["public_revision"]} if c["id"] in imported else c
        for c in cards
    ]


def _project_message(message, current_cards, sources_changed):
    cards = [
        {**current_cards[card["id"]], "unconfirmed": card.get("unconfirmed") or []}
        for card in message.properties if card["id"] in current_cards
    ] if not sources_changed else []
    projected = {card["id"]: card for card in cards}
    changed = sources_changed or any(
        saved["id"] not in projected
        or any(
            projected[saved["id"]][field] != saved[field]
            for field in projected[saved["id"]].keys() & saved.keys()
        )
        for saved in message.properties
    )
    return {
        "text": CHANGED if changed else message.text,
        "properties": cards,
        "presentation": [{"kind": "text", "text": CHANGED}] if changed else message.presentation,
        "changed": changed,
    }


@transaction.atomic
def project_messages(messages):
    """Project already scoped messages against one read of their referenced offers."""
    messages = list(messages)
    if not messages:
        return {}
    source_ids = {int(ref) for message in messages for ref in message.public_sources}
    card_ids = {card["id"] for message in messages for card in message.properties}
    list(
        Property.objects.select_for_update()
        .filter(pk__in=source_ids | card_ids)
        .filter(Q(pk__in=source_ids) | Q(origin="easybroker"))
        .order_by("pk")
    )
    current_versions = versions(source_ids)
    changed = {}
    visible_card_ids = set()
    for message in messages:
        current = {
            key: current_versions[key]
            for ref in message.public_sources
            if (key := str(int(ref))) in current_versions
        }
        changed[message.pk] = current != message.public_sources
        if not changed[message.pk]:
            visible_card_ids.update(card["id"] for card in message.properties)
    current_cards = {
        card["id"]: card for card in project_cards([{"id": pk} for pk in visible_card_ids])
    }
    return {
        message.pk: _project_message(message, current_cards, changed[message.pk])
        for message in messages
    }


def message_projection(message):
    return project_messages([message])[message.pk]


def public_title(prop):
    if prop.origin == "easybroker" and not public_inventory().filter(pk=prop.pk).exists():
        return f"Propiedad {prop.reference}"
    return prop.title
