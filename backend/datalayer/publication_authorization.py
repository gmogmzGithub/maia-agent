"""Explicit prior approval, checked again under the publication transaction."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from datalayer.capture_approval import active_agreement, commercial_data
from datalayer.models import Capture, Property


def authorize(capture, actor, enabled):
    capture.publication_authorization = ({
        "data": commercial_data(capture.data),
        "reviewed_at": capture.verified_at.isoformat(),
        "actor_id": actor.pk, "authorized_at": timezone.now().isoformat(),
        "state": "waiting", "reason": "",
    } if enabled else {})


def matches(capture):
    auth = capture.publication_authorization
    return bool(auth and capture.verified_at and auth.get("data") == commercial_data(capture.data)
                and auth.get("reviewed_at") == capture.verified_at.isoformat())


def clear(capture):
    capture.publication_authorization = {}


def _set_state(capture, state, reason="", **metadata):
    capture.publication_authorization = {
        **capture.publication_authorization, **metadata, "state": state, "reason": reason,
    }
    capture.save(update_fields=["publication_authorization"])


def awaiting_worker(capture):
    return capture.publication_authorization.get("state") in {"queued", "technical_error"}


def preparing(capture):
    return capture.publication_authorization.get("state") in {"waiting", "queued"}


def stopped(capture):
    return capture.publication_authorization.get("state") in {"blocked", "technical_error", "failed"}


def queue(capture):
    if not capture.publication_authorization:
        return
    from worker.dispatch import enqueue_publication
    _set_state(capture, "queued")
    enqueue_publication(capture.pk)


@transaction.atomic
def publish(capture_id):
    from datalayer.capture_events import record_change as event
    capture = Capture.objects.select_for_update().get(pk=capture_id)
    if capture.status == "published" or not awaiting_worker(capture):
        return
    reason = ""
    if not matches(capture):
        reason = "La aprobación cambió. Revisa y autoriza nuevamente."
    elif capture.status != "accepted":
        reason = "La exclusividad ya no permite publicar. Revisa el expediente."
    elif capture.pending_request:
        reason = "Resuelve la solicitud del propietario antes de publicar."
    else:
        try:
            # Nested savepoint also rolls back a domain validation with partial writes.
            with transaction.atomic():
                set_publication(capture.property_id, True)
        except (ValidationError, ValueError) as exc:
            reason = exc.messages[0] if isinstance(exc, ValidationError) else str(exc)
    if reason:
        _set_state(capture, "blocked", reason)
        event(capture, None, "publication_blocked", reason)
        return
    capture.refresh_from_db()
    event(capture, None, "automatic_publication")


def projection(capture):
    auth = capture.publication_authorization
    return {key: auth[key] for key in ("state", "reason", "authorized_at") if key in auth}


@transaction.atomic
def record_failure(capture_id):
    from datalayer.capture_events import record_change

    capture = Capture.objects.select_for_update().get(pk=capture_id)
    if not awaiting_worker(capture):
        return
    attempts = capture.publication_authorization.get("attempts", 0) + 1
    failed = attempts >= 4
    reason = (
        "Fallaron los intentos automáticos. Revisa el expediente y publica manualmente."
        if failed else "No pudimos completar la publicación. Reintentaremos de forma segura."
    )
    _set_state(capture, "failed" if failed else "technical_error", reason,
               attempts=attempts, failed_at=timezone.now().isoformat())
    if attempts in {1, 4}:
        record_change(capture, None, "publication_failed" if failed else "publication_retrying")


@transaction.atomic
def set_publication(property_id, published, *, actor=None):
    from datalayer.inventory import notify_unpublished

    capture = Capture.objects.select_for_update().filter(property_id=property_id).first()
    if published and capture:
        ensure_publishable(capture)
    prop = Property.objects.select_for_update().get(pk=property_id)
    if actor is not None:
        from datalayer.access import require_record
        require_record(actor, prop, "property")
    if prop.origin == "easybroker":
        from datalayer.easybroker.publication import set_imported_publication

        return set_imported_publication(prop, published, actor=actor)
    if published:
        from datalayer.closings import ensure_offer_open

        ensure_offer_open(prop)
        if prop.withdrawn_at:
            raise ValidationError(
                "La propiedad está retirada. Revisa su ficha antes de volver a publicarla."
            )
    was_published = prop.published
    if was_published != published:
        prop.published = published
        prop.save(update_fields=["published", "updated_at"])
        notify_unpublished(prop, was_published)
    if capture and (published or capture.status == "published"):
        capture.status = "published" if published else "accepted"
        capture.save(update_fields=["status", "updated_at"])
    if capture and capture.publication_authorization:
        _set_state(capture, "published" if published else "cancelled")
    if not capture and published and not was_published:
        from datalayer.property_records import record

        record(prop, actor, "publication_published")
    if capture and was_published != published:
        from datalayer.capture_events import record_change as record_capture
        record_capture(capture, actor, "publication_published" if published else "publication_unpublished")
    return prop


def ensure_publishable(capture):
    if (
        capture.status not in {"accepted", "published"}
        or not capture.verified_at
        or not active_agreement(capture)
    ):
        raise ValidationError(
            {"published": "La captación necesita revisión y exclusividad vigente aceptada."}
        )
    photos = (sum(asset.kind == "photo" for asset in capture.read_assets)
              if hasattr(capture, "read_assets") else capture.assets.filter(kind="photo").count())
    if photos < 5:
        raise ValidationError({"published": "La captación necesita cinco fotos."})


def publication_work(capture):
    if capture.status != "accepted" or not capture.property_id or capture.property.published:
        return None
    from datalayer.closings import ensure_offer_open

    reason = ""
    try:
        ensure_publishable(capture)
        ensure_offer_open(capture.property)
        if capture.property.withdrawn_at:
            reason = "La propiedad está retirada. Revisa su comercialización."
        elif capture.pending_request:
            reason = "Resuelve la solicitud del propietario antes de publicar."
    except ValidationError as exc:
        reason = exc.messages[0]
    auth = capture.publication_authorization
    queued = auth.get("state") == "queued" and not reason
    blocked = bool(reason) or stopped(capture)
    return {
        "pending": not queued,
        "ready": not queued and not reason,
        "reason": reason
        or (
            auth.get("reason", "")
            if blocked
            else "Publicación automática en preparación"
            if queued
            else "Publicar inmueble: exclusividad aceptada"
        ),
        "priority": 0 if blocked else 2,
    }
