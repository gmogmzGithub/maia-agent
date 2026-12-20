from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import OuterRef, Subquery

from datalayer.models import OfferClosure, Property
from datalayer.public_inventory import (
    property_fields,
)
from datalayer.public_inventory import (
    public_inventory as public_inventory,
)
from datalayer.public_inventory import (
    public_property as public_property,
)
from datalayer.public_inventory import (
    search_inventory as search_inventory,
)
from datalayer.publication_authorization import set_publication as set_publication
from datalayer.schemas import PropertyInput


def managed_inventory():
    closing = OfferClosure.objects.filter(
        offer_id=OuterRef("pk"), period=OuterRef("commercialization_round"),
    )
    return (
        Property.objects.select_related("capture")
        .annotate(current_closing_id=Subquery(closing.values("closing_id")[:1]))
        .order_by("-updated_at")
    )


def managed_property(prop):
    from datalayer.property_records import capture_facts

    closing_id = prop.current_closing_id if hasattr(prop, "current_closing_id") else (
        OfferClosure.objects.filter(offer=prop, period=prop.commercialization_round)
        .values_list("closing_id", flat=True).first()
    )
    capture = getattr(prop, "capture", None)
    source_current = None
    if prop.origin == "easybroker" and closing_id is None:
        from datalayer.easybroker.profiles import current_facts

        source_current = current_facts(prop).model_dump(mode="json")
    status = (
        ("sold" if prop.operation == "sale" else "rented")
        if closing_id is not None
        else "withdrawn"
        if prop.withdrawn_at or capture and capture.status in {"withdrawn", "rejected", "expired"}
        else "available"
    )
    return {
        **property_fields(prop, include_address=True),
        "origin": prop.origin,
        "source_current": source_current,
        "published": prop.published,
        "internal_notes": prop.internal_notes,
        "advisor_id": prop.advisor_id,
        "capture_id": str(capture.pk) if capture else None,
        "private_data": capture_facts(capture.data).model_dump(mode="json")
        if capture
        else prop.private_data,
        "land_m2": str(prop.land_m2) if prop.land_m2 is not None else None,
        "private_m2": str(prop.private_m2) if prop.private_m2 is not None else None,
        "commercial_status": status,
        "closing_id": str(closing_id) if closing_id is not None else None,
        "withdrawn_at": prop.withdrawn_at.isoformat() if prop.withdrawn_at else None,
    }


@transaction.atomic
def save_property(data: PropertyInput, prop=None, *, actor=None):
    from datalayer.access import Access
    from datalayer.property_records import record
    access = Access(actor) if actor is not None else None
    if access:
        access.require_assignment(data.advisor_id)
        if prop is None:
            access.require_property_creation(data.advisor_id)

    if prop:
        from datalayer.models import Capture

        capture = Capture.objects.select_for_update().filter(property_id=prop.pk).first()
        prop = Property.objects.select_for_update().get(pk=prop.pk)
        if access:
            access.require_record(prop, "property")
        if prop.origin != "local":
            raise ValidationError(
                "Revisa esta oferta desde EasyBroker; sus hechos pertenecen al origen."
            )
        from datalayer.closings import ensure_offer_open

        ensure_offer_open(prop)
        if prop.withdrawn_at and data.published:
            raise ValidationError(
                "Primero vuelve a comercializar expresamente la propiedad retirada."
            )
        if capture:
            raise ValidationError(
                {
                    "property": "Edita esta propiedad desde Captación para conservar la revisión y exclusividad."
                }
            )
        record(prop, actor, "before_edit")
    was_published = bool(prop and prop.published)
    prop = prop or Property()
    for key, value in data.model_dump(exclude_unset=True).items():
        if key == "private_data":
            if value is not None:
                prop.private_data = data.private_data.model_dump(mode="json")
            continue
        setattr(prop, key, [str(url) for url in value] if key == "photos" else value)
    if prop.is_presale and prop.operation != "sale":
        raise ValidationError({"operation": "Preventa corresponde a venta."})
    prop.full_clean()
    prop.save()
    record(prop, actor, "saved")
    notify_unpublished(prop, was_published)
    return prop


def notify_unpublished(prop, was_published):
    if was_published and not prop.published:
        from django.utils import timezone

        from datalayer.appointments import notify_appointment

        for appointment in prop.appointments.filter(
            status__in=["pending", "confirmed", "review"], end__gt=timezone.now()
        ):
            notify_appointment(
                appointment,
                f"unpublished:{prop.pk}:{prop.updated_at.isoformat()}:{appointment.pk}",
                "Propiedad despublicada con visita pendiente. El asesor debe decidir; la cita no fue cancelada.",
                notify_client=False,
            )
