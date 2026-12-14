
import pytest
from django.db import transaction

from datalayer import captures, owner_notices
from datalayer.deliveries import delivery, incident
from datalayer.team_notices import capture_notice
from tests.test_appointments import setup as setup
from tests.test_capture import approved, draft  # noqa: F401
from tests.test_capture import owner as owner

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("action", ["approve", "unknown", "assign"])
def test_review_rejects_ineligible_action_or_missing_assignment(owner, action):
    capture, staff = approved(owner)
    with pytest.raises(ValueError):
        captures.review(capture.pk, staff, {"action": action, "revision": capture.revision})


@pytest.mark.parametrize("value", ["NaN", "0", "-1", "invalid", "1000000000000"])
def test_valuation_requires_finite_positive_bounded_amount(owner, value):
    capture, staff = approved(owner)
    with pytest.raises(ValueError, match="opinión de valor"):
        captures.review(
            capture.pk,
            staff,
            {"action": "valuation", "valuation": value, "revision": capture.revision},
        )
    capture.refresh_from_db()
    assert not capture.valuation


def test_only_drafts_can_be_edited_and_reviewed_photos_are_bounded(owner):
    capture, staff = approved(owner)
    with pytest.raises(ValueError, match="borradores"):
        captures.save_draft(owner, capture.data, capture.pk, capture.revision)
    assert captures.submit(capture.pk, owner, capture.revision).pk == capture.pk
    fresh = draft(owner, photos=21)
    with pytest.raises(ValueError, match="20 fotos"):
        captures.submit(fresh.pk, owner, fresh.revision)
    with pytest.raises(ValueError, match="borrador"):
        captures.review(fresh.pk, staff, {"action": "approve", "revision": fresh.revision})
    with pytest.raises(ValueError, match="revisa"):
        captures.review(
            captures.submit(draft(owner).pk, owner, 1).pk, staff, {"action": "renew", "revision": 2}
        )


def test_owner_requests_need_valid_kind_and_a_submitted_record(owner):
    capture = draft(owner)
    with pytest.raises(ValueError):
        captures.owner_request(capture.pk, owner, "unknown", "Petición")
    with pytest.raises(ValueError, match="borrador"):
        captures.owner_request(capture.pk, owner, "change", "Cambiar precio")
    with pytest.raises(ValueError):
        owner_notices.request_acceptance(capture)
    assert owner_notices.published(capture) is None
    assert owner_notices.current(None, {}) is False
    assert owner_notices.current(capture, {"notice": "unknown"}) is False


@pytest.mark.parametrize(
    "action,status,expected",
    [
        ("Nueva solicitud", "submitted", True),
        ("Nueva solicitud", "approved", False),
        ("Captación aprobada", "approved", True),
        ("Captación aprobada", "submitted", False),
        ("Exclusividad aceptada", "accepted", True),
        ("Exclusividad aceptada", "approved", False),
        ("Exclusividad vencida", "expired", True),
        ("Exclusividad vencida", "approved", False),
        ("Propiedad despublicada", "approved", True),
        ("Publicación detenida", "approved", False),
        ("Solicitud del propietario", "approved", False),
        ("Cambio de asesor responsable", "approved", True),
    ],
)
def test_team_incidents_remain_only_while_their_action_is_current(owner, action, status, expected):
    capture, _ = approved(owner)
    capture.status = status
    capture.save()
    row = capture_notice(capture, action, milestone=capture.events.latest("pk"))
    row.status = "blocked"
    row.save()
    assert incident(row) is expected


@pytest.mark.parametrize(
    "change",
    ["wrong_token", "wrong_receipt", "wrong_recipient", "wrong_status", "non_numeric_token"],
)
def test_owner_receipt_cannot_update_another_attempt_or_recipient(owner, change):
    capture, _ = approved(owner)
    row = capture.deliveries.get(channel="whatsapp", attachment__notice="approval")
    row.provider = "meta"
    row.provider_id = "receipt-one"
    row.status = "sending"
    row.attachment = {**row.attachment, "send_token": "attempt-one"}
    row.save()
    callback = {
        "id": row.provider_id,
        "status": "delivered",
        "recipient_id": row.recipient.lstrip("+"),
        "biz_opaque_callback_data": f"capture:{row.pk}:attempt-one",
    }
    if change == "wrong_token":
        callback["biz_opaque_callback_data"] = f"capture:{row.pk}:wrong"
    if change == "wrong_receipt":
        callback["id"] = "other-receipt"
    if change == "wrong_recipient":
        callback["recipient_id"] = "523312345679"
    if change == "wrong_status":
        row.status = "blocked"
        row.save()
    if change == "non_numeric_token":
        callback["id"] = "other"
        callback["biz_opaque_callback_data"] = "capture:bad:wrong"
    with transaction.atomic():
        owner_notices.apply_whatsapp_status(callback)
    row.refresh_from_db()
    assert row.status == ("blocked" if change == "wrong_status" else "sending")


def test_owner_timeline_ignores_unrelated_messages_and_tracks_latest_channel(owner):
    capture, _ = approved(owner)
    delivery(
        "email", "unrelated", owner.email, "Otro propósito", "No pertenece al expediente", capture
    )
    owner_notices.update(capture, "update-one", "Cambio", "Texto público")
    owner_notices.update(capture, "update-two", "Cambio dos", "Más información")
    notices = owner_notices.projection(capture)
    timeline = owner_notices.timeline(capture)
    assert all(row["notice"] in {"approval", "update"} for row in notices)
    assert not any(row["title"] == "Otro propósito" for row in timeline)
    assert sum(row["notice"] == "update" for row in notices) == 2


@pytest.mark.parametrize(
    "status,key,headline,title",
    [
        ("cancelled", "cancel-result", None, "Cita cancelada"),
        ("failed", "failed:request", None, "No se completó"),
        ("confirmed", "move-result", "Visita reprogramada", "Cita reprogramada"),
    ],
)
def test_owner_visit_notice_names_the_actual_outcome_without_internal_summary(
    owner, setup, status, key, headline, title
):
    from datalayer.models import Advisor, Appointment

    Advisor.objects.filter(is_default=True).update(is_default=False)
    capture, _ = approved(owner)
    conv, prop, conn, start = setup
    visit = Appointment.objects.create(
        conversation=conv,
        prospect=conv.prospect,
        property=capture.property,
        advisor=conn.advisor,
        connection=conn,
        connection_generation=conn.generation,
        start=start,
        end=start,
        status=status,
    )
    owner_notices.appointment_update(visit, key, headline=headline)
    assert any(row.subject.startswith(title) for row in capture.deliveries.filter(channel="email"))
