"""User-visible HTTP contracts for CRM workflows and rejected requests."""

import json
import uuid
from datetime import timedelta

import pytest
from django.test import Client

from datalayer.models import (
    Advisor,
    CaptureDelivery,
    PhysicalProperty,
    WhatsAppDelivery,
)
from tests.test_capture import approved  # noqa: F401
from tests.test_capture import owner as owner
from tests.test_closings import facts  # noqa: F401
from tests.test_closings import team as team
from tests.test_followups import setup as setup

pytestmark = pytest.mark.django_db(transaction=True)


def send(client, method, path, data=None):
    return client.generic(
        method, path, data=json.dumps(data or {}), content_type="application/json"
    )


@pytest.fixture
def admin_client(team):
    client = Client()
    client.force_login(team[0])
    return client


@pytest.mark.parametrize(
    "method,path",
    [
        ("PUT", "/api/crm/closings"),
        ("POST", "/api/crm/closings/00000000-0000-0000-0000-000000000001"),
        ("POST", "/api/crm/closings/00000000-0000-0000-0000-000000000001/preview"),
        ("GET", "/api/crm/closings/00000000-0000-0000-0000-000000000001/actions"),
        ("PUT", "/api/crm/closings/identities"),
        ("POST", "/api/crm/closings/searches"),
        ("POST", "/api/crm/closings/offers/1/proposal"),
        ("DELETE", "/api/crm/properties/1/result"),
        ("PUT", "/api/crm/easybroker/connections"),
        ("GET", "/api/crm/easybroker/connections/00000000-0000-0000-0000-000000000001/actions"),
        ("GET", "/api/crm/easybroker/connections/00000000-0000-0000-0000-000000000001/sync"),
        ("POST", "/api/crm/easybroker/runs/00000000-0000-0000-0000-000000000001"),
        ("POST", "/api/crm/easybroker/imports"),
        ("POST", "/api/crm/easybroker/imports/00000000-0000-0000-0000-000000000001"),
        ("GET", "/api/crm/easybroker/imports/00000000-0000-0000-0000-000000000001/actions"),
        ("POST", "/api/location/config"),
        ("GET", "/api/location/map-session"),
        ("GET", "/api/location/search"),
        ("POST", "/api/location/properties/1"),
        ("POST", "/api/location/points/00000000-0000-0000-0000-000000000001"),
        ("PUT", "/api/capture/account"),
        ("POST", "/api/capture/catalog"),
        ("POST", "/api/capture/requests/00000000-0000-0000-0000-000000000001/contract"),
        ("POST", "/api/capture/videos/00000000-0000-0000-0000-000000000001"),
        ("POST", "/api/crm/captures"),
        ("PUT", "/api/crm/captures/00000000-0000-0000-0000-000000000001"),
        ("GET", "/api/phone-verification"),
        ("PUT", "/api/team/invitation"),
        ("DELETE", "/api/crm/team"),
    ],
)
def test_unsupported_methods_do_not_mutate_records(admin_client, method, path):
    result = send(admin_client, method, path)
    assert result.status_code == 405, result.content


def test_closing_registry_http_roundtrip_filters_and_history(admin_client, team):
    created = send(
        admin_client,
        "POST",
        "/api/crm/closings",
        {"request_id": str(uuid.uuid4()), "data": facts(team)},
    )
    assert created.status_code == 201, created.content
    row = created.json()
    path = f"/api/crm/closings/{row['id']}"
    assert admin_client.get(path).json()["status"] == "draft"
    changed = send(
        admin_client,
        "PUT",
        path,
        {"revision": row["revision"], "data": facts(team, price="3000000")},
    )
    assert changed.status_code == 200
    preview = admin_client.get(path + "/preview").json()
    result = send(
        admin_client,
        "POST",
        path + "/actions",
        {
            "action": "confirm",
            "request_id": str(uuid.uuid4()),
            "revision": preview["revision"],
            "preview_token": preview["preview_token"],
            "reviewed_duplicates": preview["duplicates"],
        },
    )
    assert result.status_code == 200, result.content
    assert result.json()["status"] == "confirmed"
    for query in [
        "status=confirmed&operation=sale&kind=house&state=Jalisco&municipality=Guadalajara&zone=Amer&year=2022&is_test=false",
        "is_test=true",
        "offset=50",
    ]:
        listing = admin_client.get("/api/crm/closings?" + query)
        assert listing.status_code == 200
        assert listing.json()["count"] == (0 if query == "is_test=true" else 1)
    identity = admin_client.get("/api/crm/closings/identities?q=Libertad").json()["items"]
    assert len(identity) == 1 and "Libertad" in identity[0]["label"]
    assert (
        send(admin_client, "DELETE", path, {"revision": result.json()["revision"]}).status_code
        == 409
    )
    fresh = send(
        admin_client,
        "POST",
        "/api/crm/closings",
        {"request_id": str(uuid.uuid4()), "data": facts(team)},
    ).json()
    assert send(
        admin_client, "DELETE", f"/api/crm/closings/{fresh['id']}", {"revision": fresh["revision"]}
    ).json() == {"deleted": True}
    assert admin_client.get("/api/crm/closings/" + str(uuid.uuid4())).status_code == 404


def test_identity_labels_and_property_proposal_have_publicly_defined_fallbacks(admin_client, team):
    from tests.test_closings import offer

    blank = PhysicalProperty.objects.create()
    prop = offer()
    prop.physical_property = PhysicalProperty.objects.create()
    prop.save()
    response = admin_client.get("/api/crm/closings/identities").json()["items"]
    assert any(row["label"] == str(blank.pk) for row in response)
    assert any(prop.reference in row["label"] for row in response)
    proposal = admin_client.get(f"/api/crm/closings/offers/{prop.pk}/proposal").json()
    assert proposal["physical_property_id"] == str(prop.physical_property_id)
    prop.physical_property = None
    prop.save()
    assert (
        admin_client.get(f"/api/crm/closings/offers/{prop.pk}/proposal").json()[
            "physical_property_id"
        ]
        is None
    )
    source = PhysicalProperty.objects.create()
    linked = send(
        admin_client,
        "POST",
        "/api/crm/closings/identities",
        {
            "source_id": str(source.pk),
            "target_id": str(blank.pk),
            "reason": "Mismo inmueble confirmado",
            "request_id": str(uuid.uuid4()),
        },
    )
    assert linked.status_code == 200, linked.content
    ids = {row["id"] for row in admin_client.get("/api/crm/closings/identities").json()["items"]}
    assert str(blank.pk) in ids and str(source.pk) not in ids


def test_property_result_routes_require_explicit_reason(admin_client):
    from tests.test_closings import offer

    prop = offer()
    path = f"/api/crm/properties/{prop.pk}/result"
    assert admin_client.get(path).status_code == 200
    assert send(admin_client, "POST", path, {"action": "nonsense"}).status_code == 422
    assert (
        send(
            admin_client,
            "POST",
            path,
            {
                "action": "withdraw",
                "reason": "Decisión del propietario",
                "source": admin_client.get(path).json()["source"],
            },
        ).status_code
        == 200
    )
    prop.refresh_from_db()
    assert not prop.published and prop.withdrawn_at
    assert (
        send(
            admin_client,
            "POST",
            path,
            {
                "action": "restore",
                "reason": "Volvió a estar disponible",
                "source": admin_client.get(path).json()["source"],
            },
        ).status_code
        == 200
    )
    assert (
        send(
            admin_client,
            "POST",
            path,
            {
                "action": "prepare",
                "request_id": str(uuid.uuid4()),
                "date": "2026-06-12",
                "source": admin_client.get(path).json()["source"],
                "price": "3200000",
            },
        ).status_code
        == 422
    )


def test_team_invitation_http_flow_and_invalid_tokens(admin_client, team):
    advisor = Advisor.objects.create(name="Asesora invitada")
    result = send(
        admin_client,
        "POST",
        "/api/crm/team",
        {"advisor_id": advisor.pk, "email": "invited@example.test"},
    )
    assert result.status_code == 200, result.content
    delivery = CaptureDelivery.objects.get(attachment__kind="team_invitation")
    token = delivery.body.split("token=")[1]
    guest = Client()
    assert (
        guest.get("/api/team/invitation", {"token": token}).json()["email"]
        == "invited@example.test"
    )
    assert (
        send(
            guest,
            "POST",
            "/api/team/invitation",
            {"token": token, "password": "Una-contraseña-larga-9206"},
        ).status_code
        == 200
    )
    members = admin_client.get("/api/crm/team").json()["members"]
    assert next(row for row in members if row["advisor_id"] == advisor.pk)["linked"]
    assert guest.get("/api/crm/team").status_code == 403
    assert Client().get("/api/crm/team").status_code == 403
    assert Client().get("/api/team/invitation", {"token": "invalid"}).status_code == 422


@pytest.mark.parametrize("value", ["11:15:01", "11:15:00.000001", "11:15:00+00:00"])
def test_followup_policy_rejects_seconds_and_timezone(admin_client, value):
    result = send(admin_client, "PUT", "/api/crm/followup-policy", {"send_time": value})
    assert result.status_code == 422


def test_followup_policy_and_template_validation(admin_client, setup):
    conv, cycle, template, now = setup
    assert (
        send(admin_client, "PUT", "/api/crm/followup-policy", {"send_time": "14:45"}).json()[
            "send_time"
        ]
        == "14:45:00"
    )
    assert admin_client.get("/api/crm/followup-policy").status_code == 200
    assert any(
        row["id"] == template.pk for row in admin_client.get("/api/crm/whatsapp/templates").json()
    )
    path = f"/api/crm/whatsapp/templates/{template.pk}"
    assert (
        send(admin_client, "PUT", path, {"enabled": True, "fields": ["unknown"]}).status_code == 422
    )
    assert send(
        admin_client,
        "PUT",
        path,
        {"enabled": True, "fields": ["kind", "operation", "municipality"]},
    ).json() == {"ok": True}
    assert send(admin_client, "PUT", path, {"enabled": False, "fields": []}).status_code == 200
    assert admin_client.get("/api/crm/whatsapp/review").json()["deliveries"] == []


@pytest.mark.parametrize("action", ["stop", "record_permission", "resume", "invalid"])
def test_followup_actions_apply_to_current_intention(admin_client, setup, action):
    conv, cycle, template, now = setup
    response = send(
        admin_client, "POST", f"/api/crm/prospects/{conv.prospect_id}/followup", {"action": action}
    )
    assert response.status_code == (422 if action == "invalid" else 200), response.content
    assert admin_client.get(f"/api/crm/prospects/{conv.prospect_id}/followup").status_code == 200


def test_followup_resume_rejects_closed_opted_out_and_missing_cycles(admin_client, setup):
    conv, cycle, template, now = setup
    path = f"/api/crm/prospects/{conv.prospect_id}/followup"
    conv.prospect.contact_opted_out = True
    conv.prospect.save()
    assert send(admin_client, "POST", path, {"action": "resume"}).status_code == 409
    cycle.closed_at = now
    cycle.save()
    assert send(admin_client, "POST", path, {"action": "resume"}).status_code == 409
    cycle.delete()
    assert send(admin_client, "POST", path, {"action": "resume"}).status_code == 409


def test_retry_known_rejection_preserves_distinct_unknown_results(admin_client, setup):
    from tests.test_followups import attempt

    conv, cycle, template, now = setup
    row = WhatsAppDelivery.objects.create(
        conversation=conv,
        event_key="retry-direct",
        recipient=conv.prospect.phone,
        status="failed",
        payload={},
    )
    path = f"/api/crm/whatsapp/deliveries/{row.pk}/retry"
    assert send(admin_client, "POST", path).status_code == 200
    assert send(admin_client, "POST", path).status_code == 409
    tracked = attempt(cycle)
    row.status = "failed"
    row.save()
    tracked.delivery = row
    tracked.expires_at = now - timedelta(seconds=1)
    tracked.save()
    assert send(admin_client, "POST", path).status_code == 409
    tracked.expires_at = now + timedelta(minutes=1)
    tracked.save()
    assert send(admin_client, "POST", path).status_code == 200
