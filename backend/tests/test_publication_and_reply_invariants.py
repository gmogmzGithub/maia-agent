import uuid
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone

from datalayer.easybroker.publication import public_projection
from datalayer.inventory import managed_property, set_publication
from datalayer.models import EasyBrokerListingRevision, ImportedPublicTextRevision, User
from harness.presentation.whatsapp import render_reply
from harness.replies.validation import ReplyFacts, validate_proposal
from tests.test_easybroker import approve, connection, detail, drain  # noqa: F401
from tests.test_easybroker import team as team

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize(
    "change", ["inactive_link", "stale_source", "review_required", "withdrawn"]
)
def test_imported_publication_requires_current_review_and_live_source(team, change):
    conn = connection(team)
    listing = drain(conn, detail())
    prop = approve(team, listing)
    policy = prop.import_policy
    set_publication(prop.pk, False)
    if change == "inactive_link":
        policy.primary_link.active = False
        policy.primary_link.save()
    elif change == "stale_source":
        listing.checked_at = timezone.now() - timedelta(days=2)
        listing.save()
    elif change == "review_required":
        policy.review_required = True
        policy.save()
    else:
        prop.withdrawn_at = timezone.now()
        prop.save()
    with pytest.raises(ValidationError):
        set_publication(prop.pk, True)
    with pytest.raises(ValidationError):
        public_projection(prop, {})
    assert managed_property(prop)["origin"] == "easybroker"


def test_imported_evidence_and_public_text_are_immutable(team):
    conn = connection(team)
    listing = drain(conn, detail())
    approve(team, listing)
    for row in [
        EasyBrokerListingRevision.objects.first(),
        ImportedPublicTextRevision.objects.first(),
    ]:
        with pytest.raises(ValueError, match="inmutables"):
            row.save()


@pytest.mark.parametrize("flags", [{"is_staff": False}, {"is_superuser": False}])
def test_superuser_creation_rejects_incomplete_administrative_role(flags):
    with pytest.raises(ValueError):
        User.objects.create_superuser("invalid-admin@example.test", **flags)


def test_user_manager_requires_email_and_normalizes_identity():
    with pytest.raises(ValueError):
        User.objects.create_user("")
    admin = User.objects.create_superuser("Administrator@EXAMPLE.TEST")
    assert admin.email == "administrator@example.test" and admin.is_staff and admin.is_superuser


@pytest.mark.parametrize(
    "case", ["contact_pending", "visit_pending", "confirmation_without_control"]
)
def test_reply_validation_requires_control_matching_next_interaction(case):
    visit = uuid.uuid4()
    facts = ReplyFacts(
        channel="website",
        contact_name="",
        contact_registered=case != "contact_pending",
        interest_expressed=True,
        human_requested=False,
        visit_id=visit,
    )
    value = {
        "blocks": [{"kind": "text", "text": "Revisa la información."}],
        "continuity": {"purpose": "Atender", "pending": {"kind": "name", "subject": "Nombre"}},
    }
    if case == "contact_pending":
        value["blocks"].append({"kind": "contact"})
    elif case == "visit_pending":
        value["blocks"].append({"kind": "visit", "proposal_id": str(visit)})
    else:
        value["continuity"]["pending"]["kind"] = "contact_confirmation"
    with pytest.raises(ValueError):
        validate_proposal(value, [], facts)


@pytest.mark.parametrize(
    "block", [{"kind": "contact"}, {"kind": "visit", "proposal_id": "unknown"}]
)
def test_whatsapp_renderer_rejects_web_controls_and_missing_proposals(block):
    with pytest.raises(ValueError):
        render_reply([block], [], criteria={}, base_url="https://example.test")
