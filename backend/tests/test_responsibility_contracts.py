import uuid

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from datalayer.access import Access
from datalayer.inventory import save_property, search_inventory
from datalayer.models import (
    Appointment,
    AppointmentOperation,
    Capture,
    CaptureAgreement,
    CaptureAsset,
    Conversation,
    Property,
    Prospect,
    User,
)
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


def test_crm_inventory_read_keeps_private_fields_scoped_at_large_row_counts(setup):
    _, own, conn, _ = setup
    _, _, client = advisor_account(conn.advisor)
    own.internal_notes = "Nota de mi expediente"
    own.save(update_fields=["internal_notes"])
    other = Property.objects.create(
        title="Otra ficha", operation="rent", kind="house", internal_notes="Nota ajena",
    )
    with CaptureQueriesContext(connection) as small:
        response = client.get("/api/crm/properties")
    assert response.status_code == 200
    initial = {row["id"]: row for row in response.json()}
    assert initial[own.pk]["internal_notes"] == "Nota de mi expediente"
    assert initial[other.pk]["internal_notes"] == ""

    Property.objects.bulk_create([
        Property(title=f"Ficha de carga {index}", operation="rent", kind="house")
        for index in range(25)
    ])
    with CaptureQueriesContext(connection) as large:
        response = client.get("/api/crm/properties")
    assert response.status_code == 200
    full = {row["id"]: row for row in response.json()}
    assert len(full) == len(initial) + 25
    assert {key: full[key] for key in initial} == initial
    assert len(large) <= len(small) + 1


def test_capture_lists_preserve_review_state_as_inventory_grows(setup):
    from datetime import timedelta

    _, _, conn, _ = setup
    _, advisor, staff = advisor_account(conn.advisor)
    now = timezone.now()
    owner = User.objects.create_user("capture-profile@example.test", phone="+523300000011", email_verified_at=now)
    client = Client()
    client.force_login(owner)

    def accepted_capture(title):
        offer = Property.objects.create(title=title, operation="sale", kind="house", advisor=advisor)
        row = Capture.objects.create(
            owner=owner, advisor=advisor, property=offer, status="accepted",
            verified_at=now, data={"title": title, "kind": "house"},
        )
        CaptureAgreement.objects.create(
            capture=row, version="actual", accepted_by=owner,
            accepted_at=now, expires_at=now + timedelta(days=1),
        )
        CaptureAsset.objects.bulk_create([
            CaptureAsset(capture=row, request_id=uuid.uuid4(), kind="photo",
                         position=index, file=f"capture/{index}.png", size=100, content_type="image/png")
            for index in range(5)
        ])
        return str(row.pk)

    def read_lists():
        with CaptureQueriesContext(connection) as queries:
            responses = [staff.get("/api/crm/captures"), client.get("/api/capture/requests")]
        assert [response.status_code for response in responses] == [200, 200]
        return [{row["id"]: row for row in response.json()["captures"]}
                for response in responses], len(queries)

    original = accepted_capture("Lista para revisión")
    initial, initial_queries = read_lists()
    for index in range(16):
        accepted_capture(f"Captación {index}")
    other = User.objects.create_user("other-capture@example.test")
    hidden = Capture.objects.create(owner=other, status="approved")
    final, final_queries = read_lists()
    assert len(final[0]) == len(final[1]) == 17
    assert all(str(hidden.pk) not in rows for rows in final)
    assert [rows[original] for rows in initial] == [rows[original] for rows in final]
    assert final[0][original]["work"]["publication"]["ready"] is True
    assert final[1][original]["agreement"]["version"] == "actual"
    assert len(final[1][original]["assets"]) == 5
    assert final_queries <= initial_queries + 2, (initial_queries, final_queries)


def test_crm_agenda_reads_keep_latest_operation_and_interests_at_scale(setup):
    from datetime import timedelta

    _, prop, conn, start = setup
    _, advisor, client = advisor_account(conn.advisor)
    end = start + timedelta(hours=1)

    def visit(index, owner, calendar):
        prospect = Prospect.objects.create(phone=f"+52330001{index:04}", advisor=owner)
        prospect.properties.add(prop)
        conv = Conversation.objects.create(prospect=prospect, advisor=owner)
        row = Appointment.objects.create(
            conversation=conv, prospect=prospect, property=prop, advisor=owner, start=start, end=end,
            connection=calendar, connection_generation=calendar.generation, status="confirmed",
        )
        for status in ("completed", "review"):
            AppointmentOperation.objects.create(
                appointment=row, request_id=uuid.uuid4(), action="move",
                google_id=row.google_id, start=start, end=end, status=status,
            )
        return str(row.pk), prospect.pk

    def read_lists():
        with CaptureQueriesContext(connection) as queries:
            responses = [client.get("/api/crm/appointments"), client.get("/api/crm/prospects")]
        assert [response.status_code for response in responses] == [200, 200]
        return [{row["id"]: row for row in response.json()}
                for response in responses], len(queries)

    appointment_id, prospect_id = visit(0, advisor, conn)
    initial, initial_queries = read_lists()
    for index in range(1, 17):
        visit(index, advisor, conn)
    final, final_queries = read_lists()

    assert len(final[0]) == len(initial[0]) + 16
    assert len(final[1]) == len(initial[1]) + 16
    assert final[0][appointment_id] == initial[0][appointment_id]
    assert final[0][appointment_id]["operation_status"] == "review"
    assert [row["status"] for row in final[0][appointment_id]["operations"]] == ["review", "completed"]
    assert final[1][prospect_id]["property_ids"] == [prop.pk]
    assert final_queries <= initial_queries + 2, (initial_queries, final_queries)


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
