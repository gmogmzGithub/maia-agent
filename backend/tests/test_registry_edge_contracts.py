import uuid

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from datalayer import closings
from datalayer.models import PhysicalProperty, User
from tests.test_closings import confirm, draft, facts, offer  # noqa: F401
from tests.test_closings import team as team

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"origin": "invalid"},
        {"origin": "current"},
        {"data": {"responsible_id": 99999}},
        {"data": {"buyer_id": 99999}},
    ],
)
def test_draft_requires_valid_origin_and_existing_participants(team, kwargs):
    values = {"request_id": uuid.uuid4(), "data": facts(team), **kwargs}
    with pytest.raises(ValidationError):
        closings.create_draft(team[0], **values)


def test_current_closing_rejects_a_different_physical_identity(team):
    prop = offer()
    prop.physical_property = PhysicalProperty.objects.create()
    prop.save()
    with pytest.raises(ValidationError, match="otro inmueble"):
        closings.create_draft(
            team[0],
            request_id=uuid.uuid4(),
            data=facts(team),
            origin="current",
            offer_id=prop.pk,
            physical_property_id=PhysicalProperty.objects.create().pk,
        )


def test_linking_identity_requires_reason_and_rejects_relinking(team):
    a, b = PhysicalProperty.objects.create(), PhysicalProperty.objects.create()
    with pytest.raises(ValidationError):
        closings.link_identities(team[0], a.pk, b.pk, reason="", request_id=uuid.uuid4())
    request = uuid.uuid4()
    linked = closings.link_identities(
        team[0], a.pk, b.pk, reason="Mismo inmueble", request_id=request
    )
    assert (
        closings.link_identities(team[0], a.pk, b.pk, reason="Mismo inmueble", request_id=request)
        == linked
    )
    with pytest.raises(closings.ClosingConflict):
        closings.link_identities(
            team[0], a.pk, b.pk, reason="Otra revisión", request_id=uuid.uuid4()
        )


def test_draft_revision_and_original_author_are_preserved(team):
    row = draft(team)
    with pytest.raises(closings.ClosingConflict):
        closings.update_draft(team[1], row["id"], revision=0, data=facts(team))
    with pytest.raises(closings.ClosingConflict):
        closings.delete_draft(team[1], row["id"], revision=0)
    other = User.objects.create_user("different-author@example.test", is_staff=True)
    with pytest.raises(PermissionDenied):
        closings.update_draft(other, row["id"], revision=row["revision"], data=facts(team))
    with pytest.raises(PermissionDenied):
        closings.delete_draft(other, row["id"], revision=row["revision"])
    confirmed = confirm(team, row)
    with pytest.raises(closings.ClosingConflict):
        closings.update_draft(team[0], row["id"], revision=confirmed["revision"], data=facts(team))


@pytest.mark.parametrize(
    "action,reason",
    [("invalid", ""), ("confirm", "x" * 1001), ("annul", ""), ("reverse", ""), ("correct", "")],
)
def test_closing_commands_validate_action_status_and_reason(team, action, reason):
    row = draft(team)
    with pytest.raises((ValidationError, closings.ClosingConflict)):
        closings.command(
            team[0],
            row["id"],
            action=action,
            reason=reason,
            request_id=uuid.uuid4(),
            revision=row["revision"],
        )


@pytest.mark.parametrize(
    "action,data,extra",
    [
        ("correct", {}, {}),
        ("correct", {"year": 9999}, {}),
        ("reverse", None, {"reversal_date": "2020-01-01"}),
        ("reverse", None, {"reversal_date": "9999-01-01"}),
    ],
)
def test_confirmed_closing_corrections_cannot_invent_or_reverse_impossible_dates(
    team, action, data, extra
):
    row = confirm(team, draft(team))
    values = {} if data == {} else facts(team, **(data or {})) if data else None
    with pytest.raises(ValidationError):
        closings.command(
            team[0],
            row["id"],
            action=action,
            reason="Corrección documentada",
            request_id=uuid.uuid4(),
            revision=row["revision"],
            data=values,
            **extra,
        )


def test_confirmation_checks_future_date_duplicates_and_existing_state(team):
    row = closings.create_draft(team[0], request_id=uuid.uuid4(), data=facts(team, year=9999))
    with pytest.raises(ValidationError, match="futura"):
        confirm(team, row)
    row = draft(team)
    with pytest.raises(closings.ClosingConflict, match="coincidencias"):
        confirm(team, row, preview_token="wrong")
    with pytest.raises(closings.ClosingConflict, match="duplicados"):
        confirm(team, row, reviewed_duplicates=["not-reviewed"])
    confirmed = confirm(team, row)
    with pytest.raises(closings.ClosingConflict, match="confirmado"):
        closings.command(
            team[0],
            row["id"],
            action="confirm",
            request_id=uuid.uuid4(),
            revision=confirmed["revision"],
        )
    with pytest.raises(closings.ClosingConflict, match="reabre"):
        closings.command(
            team[0],
            row["id"],
            action="reopen",
            request_id=uuid.uuid4(),
            revision=confirmed["revision"],
        )


def test_search_resolution_matches_selected_buyer_and_is_idempotent(team):
    from django.utils import timezone

    from datalayer.models import Conversation, Prospect, SearchIntent

    buyer = Prospect.objects.create(phone="+523312345678")
    conv = Conversation.objects.create(browser_id=uuid.uuid4(), prospect=buyer)
    intent = SearchIntent.objects.create(
        conversation=conv, prospect=buyer, started_at=timezone.now(), criteria={}
    )
    row = draft(team)
    with pytest.raises(closings.ClosingConflict):
        closings.resolve_search(team[0], row["id"], intent.pk, request_id=uuid.uuid4())
    prop = offer()
    row = closings.create_draft(
        team[0], request_id=uuid.uuid4(), origin="current", offer_id=prop.pk, data=facts(team)
    )
    row = confirm(team, row)
    with pytest.raises(ValidationError):
        closings.resolve_search(team[0], row["id"], intent.pk, request_id=uuid.uuid4())
    row = closings.command(
        team[0],
        row["id"],
        action="correct",
        request_id=uuid.uuid4(),
        revision=row["revision"],
        reason="Vincular comprador confirmado",
        data=facts(team, buyer_id=buyer.pk),
    )
    request = uuid.uuid4()
    result = closings.resolve_search(team[0], row["id"], intent.pk, request_id=request)
    assert closings.resolve_search(team[0], row["id"], intent.pk, request_id=request) == result
    with pytest.raises(closings.ClosingConflict):
        closings.resolve_search(team[0], row["id"], intent.pk, request_id=uuid.uuid4())
