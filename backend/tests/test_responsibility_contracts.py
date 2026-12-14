import uuid

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from datalayer.access import Access
from datalayer.inventory import save_property, search_inventory
from datalayer.models import Conversation, Property, Prospect, User
from datalayer.schemas import PropertyInput, SearchCriteria
from datalayer.tool_actions import apply_tool
from tests.test_appointments import setup as setup  # noqa: F401
from tests.test_http_workflows import send
from tests.test_operational_work import advisor_account

pytestmark = pytest.mark.django_db(transaction=True)


def property_input(advisor_id=None, **changes):
    return PropertyInput(
        title="Casa privada",
        operation="sale",
        kind="house",
        municipality="Zapopan",
        neighborhood="Centro",
        price="3000000",
        advisor_id=advisor_id,
        **changes,
    )


def test_advisor_http_commands_share_domain_permissions(setup):
    conv, prop, conn, start = setup
    user, advisor, client = advisor_account(conn.advisor)
    assert client.get(f"/api/crm/properties/{prop.pk}/visits").status_code == 200
    assert (
        client.get(
            "/api/crm/appointments/options",
            {"conversation_id": str(conv.pk), "property_id": prop.pk, "offset": 101},
        ).status_code
        == 422
    )
    assert (
        send(
            client,
            "POST",
            "/api/crm/properties",
            property_input(advisor.pk).model_dump(mode="json"),
        ).status_code
        == 200
    )
    data = property_input(advisor.pk)
    own = save_property(data, actor=user)
    assert (
        send(
            client, "PUT", f"/api/crm/properties/{own.pk}", data.model_dump(mode="json")
        ).status_code
        == 200
    )
    assert (
        send(
            client,
            "POST",
            "/api/crm/closings",
            {"request_id": str(uuid.uuid4()), "origin": "current", "offer_id": own.pk, "data": {}},
        ).status_code
        == 201
    )
    assert client.get(f"/api/crm/advisors/{advisor.pk}/calendar").status_code == 200
    assert send(client, "POST", "/api/crm/properties", []).status_code == 403
    assert (
        client.post(
            "/api/crm/properties", data="invalid json", content_type="application/json"
        ).status_code
        == 403
    )
    no_advisor = User.objects.create_user(
        "unlinked-advisor@example.test", is_staff=True, crm_role="advisor"
    )
    client.force_login(no_advisor)
    assert client.get("/api/crm/properties").status_code == 403


def test_role_policy_rejects_unowned_assignments_contacts_and_historical_links(setup):
    conv, prop, conn, start = setup
    user, advisor, _ = advisor_account(conn.advisor)
    access = Access(user)
    assert not Access(None).advisor_id
    for action in [
        lambda: access.require_calendar(99999),
        lambda: access.require_property_creation(None),
        lambda: access.require_closing_creation(None),
        lambda: access.require_contacts({"data": ["not an object"]}),
        lambda: access.require_searches(conv.prospect_id),
    ]:
        with pytest.raises(PermissionDenied):
            action()
    own_prospect = Prospect.objects.create(phone="+523312345679", advisor=advisor)
    access.require_buyer(own_prospect.pk, None)
    access.require_searches(own_prospect.pk)
    otherconv = Conversation.objects.create(browser_id=uuid.uuid4())
    otherprop = Property.objects.create(title="Ajena", operation="rent", kind="house", price=10)
    with pytest.raises(PermissionDenied):
        access.require_appointment(otherconv, otherprop)


def test_inventory_filters_and_edit_rules_preserve_private_commercial_control(setup):
    conv, prop, conn, start = setup
    admin = User.objects.create_user(
        "inventory-contracts@example.test", is_staff=True, is_superuser=True
    )
    data = property_input(
        published=True, state="Jalisco", private_data={"private_address": "Dirección exacta"}
    )
    own = save_property(data, actor=admin)
    result = search_inventory(
        SearchCriteria(kind="house", min_price="1000000", neighborhood="centro")
    )
    assert [r["id"] for r in result["results"]] == [own.pk]
    own.withdrawn_at = start
    own.save()
    with pytest.raises(ValidationError):
        save_property(data, own, actor=admin)
    with pytest.raises(ValidationError):
        save_property(
            property_input(is_presale=True).model_copy(update={"operation": "rent"}), actor=admin
        )
    own.origin = "easybroker"
    own.save()
    with pytest.raises(ValidationError):
        save_property(data, own, actor=admin)


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"property_id": "1"},
        {"property_id": 1, "show_card": "yes"},
        {"property_id": 1, "extra": True},
    ],
)
def test_property_tool_rejects_invalid_shapes_without_exposing_private_facts(arguments):
    conv = Conversation.objects.create(browser_id=uuid.uuid4())
    assert apply_tool(conv.pk, conv.revision, "get_property", arguments) == {
        "error": "invalid_arguments"
    }


def test_commercial_tool_unknown_property_name_and_followup_contracts():
    conv = Conversation.objects.create(browser_id=uuid.uuid4())
    assert apply_tool(conv.pk, conv.revision, "unknown", {}) == {"error": "unknown_tool"}
    assert apply_tool(conv.pk, conv.revision, "get_property", {"property_id": 99999}) == {
        "error": "property_not_available"
    }
    assert apply_tool(conv.pk, conv.revision, "stop_followup", {})["stopped"]
    apply_tool(conv.pk, conv.revision, "record_name", {"name": "Nombre declarado"})
    conv.refresh_from_db()
    assert conv.contact_name == "Nombre declarado"
