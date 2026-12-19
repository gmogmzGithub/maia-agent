"""Offer locks and evidence for the result of commercialization."""

import json

from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder

from datalayer.access import require_record
from datalayer.easybroker.publication import source_evidence
from datalayer.models import Capture, OfferClosure, Property


class ClosingConflict(Exception):
    pass


def lock_offer(offer_id):
    """Acquire the capture lock before the offer lock inside the caller's transaction."""
    capture = Capture.objects.select_for_update().filter(property_id=offer_id).first()
    offer = Property.objects.select_for_update().get(pk=offer_id)
    return offer, capture


def lock_authorized_offer(actor, offer_id):
    offer, capture = lock_offer(offer_id)
    require_record(actor, offer, "property")
    return offer, capture


def lock_unchanged_offer(actor, offer_id, expected, *, conflict_message):
    offer, capture = lock_authorized_offer(actor, offer_id)
    ensure_offer_open(offer)
    if property_snapshot(offer) != expected:
        raise ClosingConflict(conflict_message)
    return offer, capture


def ensure_offer_open(offer):
    closed = (
        bool(offer.read_current_closures)
        if hasattr(offer, "read_current_closures")
        else OfferClosure.objects.filter(offer=offer, period=offer.commercialization_round).exists()
    )
    if closed:
        raise ValidationError(
            "La oferta terminó por cierre. Requiere reapertura expresa si el cierre fue anulado."
        )


def property_snapshot(offer):
    from datalayer.property_records import facts

    offer = Property.objects.get(pk=offer.pk)

    return {
        "source": source_evidence(offer),
        "reference": offer.reference,
        "title": offer.title,
        "published": offer.published,
        "withdrawn_at": offer.withdrawn_at.isoformat() if offer.withdrawn_at else None,
        "asking_price": str(offer.price) if offer.price is not None else None,
        "asking_currency": offer.currency,
        "description": offer.description,
        "internal_notes": offer.internal_notes,
        "updated_at": offer.updated_at.isoformat(),
        "facts": facts(offer).model_dump(mode="json"),
    }


def closing_source_signature(closing):
    if closing.origin != "current" or not closing.offer_id:
        return None
    offer = Property.objects.get(pk=closing.offer_id)
    capture = Capture.objects.filter(property=offer).first()

    signature = {
        "external_source": source_evidence(offer),
        "offer": offer.pk,
        "updated_at": offer.updated_at.isoformat(),
        "period": offer.commercialization_round,
        "capture_revision": capture.revision if capture else None,
        "agreements": list(capture.agreements.order_by("pk").values("pk", "ended_at", "expires_at"))
        if capture
        else [],
    }
    return json.loads(json.dumps(signature, cls=DjangoJSONEncoder))
