"""Explicit prior approval, checked again under the publication transaction."""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from datalayer.capture_approval import commercial_data
from datalayer.models import Capture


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


def queue(capture):
    if not capture.publication_authorization:
        return
    from worker.tasks import publish_authorized_capture
    capture.publication_authorization = {**capture.publication_authorization, "state": "queued", "reason": ""}
    capture.save(update_fields=["publication_authorization"])
    publish_authorized_capture.defer(capture_id=str(capture.pk))


@transaction.atomic
def publish(capture_id):
    from datalayer.capture_events import record_change as event
    from datalayer.inventory import set_publication
    capture = Capture.objects.select_for_update().get(pk=capture_id)
    auth = capture.publication_authorization
    if not auth or capture.status == "published" or auth.get("state") not in {"queued", "technical_error"}:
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
        capture.publication_authorization = {**auth, "state": "blocked", "reason": reason}
        capture.save(update_fields=["publication_authorization"])
        event(capture, None, "publication_blocked", reason)
        return
    capture.refresh_from_db()
    capture.publication_authorization = {**auth, "state": "published", "reason": ""}
    capture.save(update_fields=["publication_authorization"])
    event(capture, None, "automatic_publication")


def projection(capture):
    auth = capture.publication_authorization
    return {key: auth[key] for key in ("state", "reason", "authorized_at") if key in auth}
