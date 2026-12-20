"""Point ownership, lifetime and visibility in capture and inventory."""

from datetime import timedelta

from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone

from datalayer.access import administrator, advisor_id, can_read_capture
from datalayer.models import Capture, GoogleLocation
from datalayer.public_offer_visibility import capture_is_public

TTL = timedelta(days=29)


def point_is_current(row):
    return row.expires_at > timezone.now() and row.latitude is not None


def _owned_reference(owner_id, ref):
    return GoogleLocation.objects.filter(pk=ref, owner_id=owner_id).first()


def capture_location_owner(actor, capture):
    if not can_read_capture(actor, capture):
        raise PermissionDenied("No tienes acceso a esta ubicación.")
    return capture.owner


def private_point(actor, point_id):
    row = GoogleLocation.objects.get(pk=point_id, **({} if actor.is_staff else {"owner": actor}))
    if actor.is_staff and not administrator(actor) and row.owner_id != actor.pk:
        allowed = Capture.objects.filter(
            advisor_id=advisor_id(actor), owner_id=row.owner_id, data__location_ref=str(row.pk)
        )
        if not allowed.exists():
            raise PermissionDenied("No tienes acceso a esta ubicación.")
    return point_output(row)


def valid_point(latitude, longitude):
    import math

    if isinstance(latitude, bool) or isinstance(longitude, bool):
        raise ValidationError("Punto inválido.")
    try:
        lat, lng = float(latitude), float(longitude)
    except (ValueError, TypeError):
        raise ValidationError("Punto inválido.") from None
    if (
        not math.isfinite(lat)
        or not math.isfinite(lng)
        or not (-90 <= lat <= 90 and -180 <= lng <= 180)
    ):
        raise ValidationError("Punto inválido.")
    return lat, lng


def map_point(owner, latitude, longitude):
    lat, lng = valid_point(latitude, longitude)
    # A map adjustment is not treated as a perpetual licence to Google-derived data.
    row = GoogleLocation.objects.create(
        owner=owner,
        source="map",
        latitude=lat,
        longitude=lng,
        expires_at=timezone.now() + TTL,
    )
    return point_output(row)


def point_output(row):
    fresh = point_is_current(row)
    return {
        "id": str(row.pk),
        "source": row.source,
        "expires_at": row.expires_at.isoformat(),
        "latitude": row.latitude if fresh else None,
        "longitude": row.longitude if fresh else None,
        "needs_confirmation": not fresh,
    }


def capture_point(capture):
    ref = capture.data.get("location_ref")
    if not ref:
        return None
    row = _owned_reference(capture.owner_id, ref)
    return point_output(row) if row else None


def validate_reference(owner, data, complete=False):
    ref = data.get("location_ref")
    if ref:
        row = _owned_reference(owner.pk, ref)
        if not row:
            raise ValidationError("No encontramos la ubicación de esta cuenta.")
        if complete and not point_is_current(row):
            raise ValidationError("Confirma nuevamente el punto del inmueble en el mapa.")


def public_point(prop, *, lookup_zone):
    capture = Capture.objects.filter(property_id=prop.pk).first()
    if prop.origin != "local" or not capture or not capture_is_public(capture):
        return None
    if not capture.data.get("location_ref"):
        return prop.public_location or None
    if capture.exact_location_approved:
        point = capture_point(capture)
        return (
            {"latitude": point["latitude"], "longitude": point["longitude"], "approximate": False,
             "expires_at": point["expires_at"]}
            if point and point["latitude"] is not None
            else None
        )
    return lookup_zone(prop)


def discard_expired_points(now):
    GoogleLocation.objects.filter(expires_at__lte=now).update(latitude=None, longitude=None)


def provider_points_due(now):
    refs = list(
        Capture.objects.filter(
            status__in=["draft", "submitted", "approved", "accepted", "published"]
        )
        .exclude(data__location_ref__isnull=True)
        .values_list("data__location_ref", flat=True)
    )
    return (
        GoogleLocation.objects.filter(
            pk__in=refs, source="google", expires_at__lte=now + timedelta(days=2)
        )
        .exclude(place_id="")
        .order_by("expires_at")[:30]
    )


def record_refresh(row, lat, lng, *, now):
    GoogleLocation.objects.filter(pk=row.pk, source="google").update(
        latitude=lat, longitude=lng, expires_at=now + TTL, refreshed_at=now
    )
