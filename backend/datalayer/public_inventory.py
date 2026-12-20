"""Visibility and current public facts shared by catalog, history and discovery."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Case, DecimalField, F, Func, IntegerField, Q, Value, When
from django.db.models.functions import Lower, Trim
from django.utils import timezone

from datalayer.capture_approval import active_agreement
from datalayer.capture_catalog import KINDS
from datalayer.inventory_metropolises import municipality_metropolis
from datalayer.models import Property, normalize_zone
from datalayer.schemas import SearchCriteria

PAGE_SIZE = 3
OPTIONAL_FILTERS = {
    "min_bedrooms": ("bedrooms", "gte"),
    "min_bathrooms": ("bathrooms", "gte"),
    "min_parking": ("parking", "gte"),
    "furnished": ("furnished", "exact"),
    "accepts_pets": ("accepts_pets", "exact"),
    "near_schools": ("near_schools", "exact"),
}


KIND_EQUIVALENTS = {
    "condominium": ("house", "Casa en condominio"),
    "commercial_land": ("land", "Terreno comercial"),
    "industrial_land": ("land", "Terreno industrial"),
}


def property_fields(prop, unconfirmed=None):
    return {
        "id": prop.pk,
        "reference": prop.reference,
        "title": prop.title,
        "operation": prop.operation,
        "kind": prop.kind,
        "currency": prop.currency,
        "state": prop.state,
        "subtype": prop.subtype,
        "is_presale": prop.is_presale,
        "public_location": prop.public_location,
        "details": prop.details,
        "municipality": prop.municipality,
        "neighborhood": prop.neighborhood,
        "public_address": prop.public_address,
        "price": str(prop.price) if prop.price is not None else None,
        "price_visible": prop.price_visible,
        "bedrooms": prop.bedrooms,
        "bathrooms": str(prop.bathrooms) if prop.bathrooms is not None else None,
        "parking": prop.parking,
        "area_m2": str(prop.area_m2) if prop.area_m2 is not None else None,
        "furnished": prop.furnished,
        "accepts_pets": prop.accepts_pets,
        "near_schools": prop.near_schools,
        "description": prop.description,
        "photos": prop.photos,
        "unconfirmed": unconfirmed or [],
    }


def public_property(prop, unconfirmed=None):
    if prop.origin == "easybroker":
        from datalayer.easybroker.publication import public_projection

        # Re-read under the same offer lock used by privacy/publication writes.
        with transaction.atomic():
            current = Property.objects.select_for_update().get(pk=prop.pk)
            return public_projection(current, property_fields(current, unconfirmed))
    result = property_fields(prop, unconfirmed)
    if not prop.price_visible:
        result.update(price=None, currency=None)
    return result


def public_inventory():
    # Hide an expired agreement immediately, even between maintenance runs.
    from datalayer.easybroker.publication import eligible_imports

    return (
        Property.objects.filter(published=True, withdrawn_at__isnull=True)
        .exclude(closing_periods__period=F("commercialization_round"))
        .filter(Q(origin="local") | eligible_imports())
        .filter(
            Q(capture__isnull=True)
            | Q(
                capture__status__in=["accepted", "published"],
                capture__agreements__ended_at__isnull=True,
                capture__agreements__expires_at__gt=timezone.now(),
            )
        )
        .distinct()
    )


def public_offer(property_id):
    return public_inventory().filter(pk=property_id).first()


def public_municipalities():
    places = (
        public_inventory()
        .exclude(municipality="")
        .order_by("municipality", "state")
        .values("municipality", "state")
    )
    return [
        {**place, "metropolis": municipality_metropolis(place["state"], place["municipality"])}
        for place in places
    ]


def public_property_types():
    pairs = set(public_inventory().order_by("kind", "subtype").values_list("kind", "subtype"))
    available = {kind for kind, _ in pairs}
    for kind, (base, subtype) in KIND_EQUIVALENTS.items():
        if kind in available:
            available.add(base)
        if (base, subtype) in pairs:
            available.add(kind)
    return [{"kind": kind, "label": label} for kind, (label, _) in KINDS.items() if kind in available]


def read_public_offer(property_id):
    offer = public_offer(property_id)
    return public_property(offer) if offer is not None else None


def normalized_public_label(field):
    return Func(Trim(Lower(field)), Value("áéíóúüñ"), Value("aeiouun"), function="TRANSLATE")


def public_titles_mentioned(text):
    words = Func(normalized_public_label("title"), Value("[[:punct:][:space:]]+"), Value(" "),
                 Value("g"), function="REGEXP_REPLACE")
    # Use token boundaries so a title does not match inside a longer word.
    haystack = " " + " ".join(
        "".join(char if char.isalnum() else " " for char in normalize_zone(text)).split()
    ) + " "
    needle = Func(Value(" "), Trim(words), Value(" "), function="CONCAT")
    return list(
        public_inventory().alias(title_words=words).filter(title_words__contains=" ")
        .alias(title_position=Func(Value(haystack), needle, function="STRPOS",
                                   output_field=IntegerField()))
        .filter(title_position__gt=0).order_by("pk").values("id", "title")[:PAGE_SIZE + 1]
    )


def lookup_public_title(title, municipality=None, price=None, currency=None):
    query = public_inventory().alias(lookup_title=normalized_public_label("title"))
    if price is not None or currency is not None:
        query = query.filter(price_visible=True)
    if price is not None:
        query = query.filter(price=price)
    if currency is not None:
        query = query.filter(currency=currency)
    titled = query.filter(lookup_title=normalize_zone(title))
    if municipality:
        titled = titled.alias(lookup_municipality=normalized_public_label("municipality")).filter(
            lookup_municipality=normalize_zone(municipality)
        )
    offers = list(titled.order_by("id")[:PAGE_SIZE + 1])
    if not offers and municipality:
        # A locality introduced by “en” can be part of the published title.
        offers = list(query.filter(lookup_title=normalize_zone(f"{title} en {municipality}"))
                      .order_by("id")[:PAGE_SIZE + 1])
    matches = project_cards([{"id": offer.pk} for offer in offers[:PAGE_SIZE]])
    return {"matches": matches, "more_matches": len(offers) > PAGE_SIZE}


def capture_media_is_public(capture, *, video=False):
    return bool(
        (not video or capture.status == "published")
        and capture.property_id
        and capture.property.published
        and active_agreement(capture)
    )


def versions(ids):
    ids = [int(i) for i in ids]
    imported = set(
        Property.objects.filter(pk__in=ids, origin="easybroker").values_list("pk", flat=True)
    )
    visible = dict(
        public_inventory()
        .filter(pk__in=imported)
        .values_list("pk", "import_policy__public_version")
    )
    return {str(i): str(visible[i]) if i in visible else "unavailable" for i in imported}


def project_cards(cards, *, skip_stale=True):
    if not cards:
        return []
    visible = {
        prop.pk: prop
        for prop in public_inventory().filter(pk__in=[card["id"] for card in cards])
    }
    result = []
    for card in cards:
        prop = visible.get(card["id"])
        if prop:
            try:
                result.append(public_property(prop, card.get("unconfirmed")))
            except ValidationError:
                if not skip_stale:
                    raise
    return result


def search_inventory(criteria: SearchCriteria, offset=0):
    query = public_inventory().annotate(
        public_price=Case(
            When(price_visible=True, then=F("price")),
            default=Value(None),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )
    )
    for field in ("operation", "municipality", "state", "is_presale"):
        value = getattr(criteria, field)
        if value is not None:
            query = query.filter(**{field: value})
    if criteria.kind in KIND_EQUIVALENTS:
        base, subtype = KIND_EQUIVALENTS[criteria.kind]
        query = query.filter(Q(kind=criteria.kind) | Q(kind=base, subtype=subtype))
    elif criteria.kind:
        query = query.filter(
            Q(kind=criteria.kind)
            | Q(kind__in=[key for key, (base, _) in KIND_EQUIVALENTS.items() if base == criteria.kind])
        )
    if criteria.currency or criteria.min_price is not None or criteria.max_price is not None:
        query = query.filter(price_visible=True, currency=criteria.currency or "MXN")
    if criteria.neighborhood:
        query = query.filter(normalized_zone__contains=normalize_zone(criteria.neighborhood))
    if criteria.min_price is not None:
        query = query.filter(public_price__gte=criteria.min_price)
    if criteria.max_price is not None:
        query = query.filter(public_price__lte=criteria.max_price)
    unknown_count = Value(0, output_field=IntegerField())
    checked = []
    for criterion, (field, lookup) in OPTIONAL_FILTERS.items():
        value = getattr(criteria, criterion)
        if value is None:
            continue
        checked.append(field)
        match = Q(**{f"{field}__{lookup}": value})
        if not criteria.verified_only:
            match |= Q(**{f"{field}__isnull": True})
        query = query.filter(match)
        unknown_count += Case(
            When(**{f"{field}__isnull": True}, then=Value(1)),
            default=Value(0),
            output_field=IntegerField(),
        )
    query = query.annotate(unknown_count=unknown_count).order_by(
        "unknown_count", "public_price", "id"
    )
    total = query.count()
    results = [
        public_property(prop, [key for key in checked if getattr(prop, key) is None])
        for prop in query[offset : offset + PAGE_SIZE]
    ]
    return {
        "results": results,
        "total": total,
        "next_offset": offset + PAGE_SIZE if offset + PAGE_SIZE < total else None,
        "criteria": criteria.model_dump(mode="json"),
    }
