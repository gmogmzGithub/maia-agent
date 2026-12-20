"""User-visible HTTP contracts for CRM workflows and rejected requests."""

import json
import uuid
from datetime import timedelta

import pytest
from django.test import Client
from django.urls import URLPattern, resolve
from procrastinate.contrib.django.models import ProcrastinateJob

from datalayer.models import (
    Advisor,
    Capture,
    CaptureDelivery,
    Closing,
    EasyBrokerSyncRun,
    PhysicalProperty,
    Property,
    User,
    WhatsAppDelivery,
)
from tests.test_capture import (
    approved,  # noqa: F401
    draft,
)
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


MANUAL_UNSUPPORTED_METHODS = [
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
    ("GET", "/api/capture/description-suggestion"),
    ("POST", "/api/capture/requests/00000000-0000-0000-0000-000000000001/contract"),
    ("POST", "/api/capture/videos/00000000-0000-0000-0000-000000000001"),
    ("POST", "/api/crm/captures"),
    ("PUT", "/api/crm/captures/00000000-0000-0000-0000-000000000001"),
    ("GET", "/api/phone-verification"),
    ("PUT", "/api/team/invitation"),
    ("DELETE", "/api/crm/team"),
    ("GET", "/api/auth/login"),
    ("GET", "/api/auth/logout"),
    ("POST", "/api/capture/assets/00000000-0000-0000-0000-000000000001"),
    ("GET", "/api/capture/mail/webhook"),
    ("PUT", "/api/capture/requests"),
    ("PUT", "/api/capture/requests/00000000-0000-0000-0000-000000000001"),
    ("GET", "/api/capture/requests/00000000-0000-0000-0000-000000000001/upload"),
    ("POST", "/api/robots.txt"),
    ("POST", "/api/session"),
    ("POST", "/api/sitemap.xml"),
    ("PUT", "/api/whatsapp/webhook"),
]


def test_each_manual_api_route_has_a_method_contract():
    from maia.urls import urlpatterns

    declared = {
        str(pattern.pattern) for pattern in urlpatterns
        if isinstance(pattern, URLPattern) and str(pattern.pattern).startswith("api/")
    }
    covered = {resolve(path).route for _, path in MANUAL_UNSUPPORTED_METHODS}
    assert declared == covered


RECORD_ID = "00000000-0000-0000-0000-000000000001"
MANUAL_CRM_AUTHORIZATION = [
    ("GET", "/api/crm/team"),
    ("POST", "/api/crm/team"),
    ("GET", "/api/crm/captures"),
    ("GET", f"/api/crm/captures/{RECORD_ID}"),
    ("POST", f"/api/crm/captures/{RECORD_ID}"),
    ("GET", "/api/crm/closings"),
    ("POST", "/api/crm/closings"),
    ("GET", f"/api/crm/closings/{RECORD_ID}"),
    ("PUT", f"/api/crm/closings/{RECORD_ID}"),
    ("DELETE", f"/api/crm/closings/{RECORD_ID}"),
    ("GET", f"/api/crm/closings/{RECORD_ID}/preview"),
    ("POST", f"/api/crm/closings/{RECORD_ID}/actions"),
    ("GET", "/api/crm/closings/identities"),
    ("POST", "/api/crm/closings/identities"),
    ("GET", "/api/crm/closings/searches"),
    ("GET", "/api/crm/closings/offers/1/proposal"),
    ("GET", "/api/crm/properties/1/result"),
    ("POST", "/api/crm/properties/1/result"),
    ("GET", "/api/crm/easybroker/connections"),
    ("POST", "/api/crm/easybroker/connections"),
    ("POST", f"/api/crm/easybroker/connections/{RECORD_ID}/actions"),
    ("POST", f"/api/crm/easybroker/connections/{RECORD_ID}/sync"),
    ("GET", f"/api/crm/easybroker/runs/{RECORD_ID}"),
    ("GET", "/api/crm/easybroker/imports"),
    ("GET", f"/api/crm/easybroker/imports/{RECORD_ID}"),
    ("POST", f"/api/crm/easybroker/imports/{RECORD_ID}/actions"),
]
MANUAL_CRM_WRITES = [(method, path) for method, path in MANUAL_CRM_AUTHORIZATION if method != "GET"]
MANUAL_CRM_ADMINISTRATION = [
    (method, path) for method, path in MANUAL_CRM_AUTHORIZATION
    if path == "/api/crm/team" or path.startswith("/api/crm/easybroker/")
]
MANUAL_CRM_RECORDS = [Advisor, Capture, CaptureDelivery, Closing, EasyBrokerSyncRun, Property, ProcrastinateJob]


def test_each_manual_crm_route_has_an_authorization_contract():
    from maia.urls import urlpatterns

    declared = {
        str(pattern.pattern) for pattern in urlpatterns
        if isinstance(pattern, URLPattern) and str(pattern.pattern).startswith("api/crm/")
    }
    covered = {resolve(path).route for _, path in MANUAL_CRM_AUTHORIZATION}
    assert declared == covered


@pytest.mark.parametrize("role", ["visitor", "owner"])
@pytest.mark.parametrize("method,path", MANUAL_CRM_AUTHORIZATION)
def test_manual_crm_requires_staff(request, role, method, path):
    client = Client(enforce_csrf_checks=True)
    if role == "owner":
        client.force_login(request.getfixturevalue("owner"))
    session = client.get("/api/session")
    assert session.status_code == 200 and session.json()["staff"] is False
    before = [model.objects.count() for model in MANUAL_CRM_RECORDS]
    response = client.generic(
        method, path, "{}", "application/json", HTTP_X_CSRFTOKEN=session.json()["csrf_token"],
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "Se requiere acceso del equipo."}
    assert response["Cache-Control"] == "private, no-store"
    assert [model.objects.count() for model in MANUAL_CRM_RECORDS] == before


@pytest.mark.parametrize("method,path", MANUAL_CRM_ADMINISTRATION)
def test_manual_administration_requires_admin_role(method, path):
    advisor = User.objects.create_user("advisor-contract@example.test", is_staff=True, crm_role="advisor")
    Advisor.objects.create(name="Asesora enlazada", user=advisor)
    client = Client(enforce_csrf_checks=True)
    client.force_login(advisor)
    session = client.get("/api/session").json()
    assert session["role"] == "advisor" and session["advisor_id"] is not None
    assert client.get("/api/crm/captures").status_code == 200
    before = [model.objects.count() for model in MANUAL_CRM_RECORDS]
    response = client.generic(method, path, "{}", "application/json", HTTP_X_CSRFTOKEN=session["csrf_token"])
    assert response.status_code == 403
    assert response.json() == {"detail": "No tienes acceso a esta operación o expediente."}
    assert response["Cache-Control"] == "private, no-store"
    assert [model.objects.count() for model in MANUAL_CRM_RECORDS] == before


@pytest.mark.parametrize("method,path", MANUAL_CRM_WRITES)
def test_manual_crm_requires_csrf_for_staff_writes(team, method, path):
    client = Client(enforce_csrf_checks=True)
    client.force_login(team[0])
    assert client.get("/api/session").json()["staff"] is True
    response = send(client, method, path)
    assert response.status_code == 403 and b"CSRF" in response.content
    assert response["Cache-Control"] == "private, no-store"


@pytest.mark.parametrize("raw", ["{", "[]"], ids=["malformed", "array"])
@pytest.mark.parametrize("method,path", MANUAL_CRM_WRITES)
def test_manual_crm_rejects_invalid_json_without_queueing(team, method, path, raw):
    client = Client(enforce_csrf_checks=True)
    client.force_login(team[0])
    token = client.get("/api/session").json()["csrf_token"]
    before = [model.objects.count() for model in MANUAL_CRM_RECORDS]
    response = client.generic(method, path, raw, "application/json", HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 422
    assert set(response.json()) == {"detail"} and response.json()["detail"]
    assert response["Cache-Control"] == "private, no-store"
    assert [model.objects.count() for model in MANUAL_CRM_RECORDS] == before


@pytest.mark.parametrize("method,path", MANUAL_UNSUPPORTED_METHODS)
def test_unsupported_methods_do_not_mutate_records(admin_client, request, method, path):
    route = resolve(path).route
    client = admin_client
    if path.startswith(("/api/capture/requests", "/api/capture/assets")):
        owner = request.getfixturevalue("owner")
        client = Client()
        client.force_login(owner)
        if route == "api/capture/requests/<uuid:capture_id>":
            path = f"/api/capture/requests/{draft(owner).pk}"
        if route == "api/capture/assets/<uuid:asset_id>":
            path = f"/api/capture/assets/{draft(owner, photos=1).assets.get().pk}"
    records = [Capture, CaptureDelivery, Closing, Property, ProcrastinateJob]
    before = [model.objects.count() for model in records]
    result = send(client, method, path)
    assert result.status_code == 405, result.content
    assert [model.objects.count() for model in records] == before

    standard_allow = {
        "api/auth/login": "POST", "api/auth/logout": "POST", "api/session": "GET",
        "api/capture/description-suggestion": "POST",
        "api/capture/mail/webhook": "POST", "api/whatsapp/webhook": "GET, POST",
        "api/robots.txt": "GET, HEAD", "api/sitemap.xml": "GET, HEAD",
    }
    if route in standard_allow:
        assert result.headers["Allow"] == standard_allow[route]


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


def test_reassignment_moves_capture_offer_and_closing_access_in_existing_sessions(owner, team):
    from tests.test_operational_work import advisor_account

    capture, _ = approved(owner)
    _, original_advisor, original = advisor_account(capture.advisor)
    _, next_advisor, replacement = advisor_account(email="replacement-contract@example.test")
    admin = Client()
    admin.force_login(team[0])
    offer_id = capture.property_id
    capture_path = f"/api/crm/captures/{capture.pk}"
    result_path = f"/api/crm/properties/{offer_id}/result"
    proposal_path = f"/api/crm/closings/offers/{offer_id}/proposal"
    pdf_path = f"/api/capture/requests/{capture.pk}/contract"
    created = send(original, "POST", "/api/crm/closings", {
        "request_id": str(uuid.uuid4()), "origin": "current", "offer_id": offer_id, "data": facts(team),
    })
    assert created.status_code == 201, created.content
    closing = created.json()
    closing_path = f"/api/crm/closings/{closing['id']}"
    protected_reads = [capture_path, result_path, proposal_path, closing_path, closing_path + "/preview"]

    def assert_access(authorized, denied, advisor):
        for path in protected_reads:
            allowed = authorized.get(path)
            rejected = denied.get(path)
            assert allowed.status_code == 200, (path, allowed.status_code)
            assert allowed["Content-Type"] == "application/json"
            assert allowed["Cache-Control"] == rejected["Cache-Control"] == "private, no-store"
            assert rejected.status_code == 403
            assert rejected.json() == {"detail": "No tienes acceso a esta operación o expediente."}

        assert authorized.get(capture_path).json()["advisor_id"] == advisor.pk
        assert authorized.get(closing_path).json()["data"]["street"] == "Libertad"
        assert [row["id"] for row in authorized.get("/api/crm/captures").json()["captures"]] == [str(capture.pk)]
        assert [row["id"] for row in authorized.get("/api/crm/closings").json()["items"]] == [closing["id"]]
        assert denied.get("/api/crm/captures").json()["captures"] == []
        assert denied.get("/api/crm/closings").json()["items"] == []
        pdf = authorized.get(pdf_path)
        assert pdf.status_code == 200 and pdf["Content-Type"] == "application/pdf"
        assert pdf["Cache-Control"] == "private, no-store"
        assert b"".join(pdf.streaming_content).startswith(b"%PDF-")
        assert denied.get(pdf_path).status_code == 404

    assert_access(original, replacement, original_advisor)
    moved = send(admin, "POST", capture_path, {
        "action": "assign", "revision": capture.revision, "advisor_id": next_advisor.pk,
    })
    assert moved.status_code == 200 and moved.json()["status"] == "approved"
    assert_access(replacement, original, next_advisor)

    patch = {"revision": closing["revision"], "data": facts(team, price="3000000")}
    assert send(original, "PUT", closing_path, patch).status_code == 403
    assert send(original, "POST", capture_path, {
        "action": "reject", "revision": moved.json()["revision"],
    }).status_code == 403
    assert admin.get(closing_path).json()["revision"] == closing["revision"]
    assert admin.get(capture_path).json()["revision"] == moved.json()["revision"]
    denied_edit = send(replacement, "PUT", closing_path, patch)
    assert denied_edit.status_code == 403
    assert denied_edit.json() == {"detail": "Solo el autor o un administrador puede editar este borrador."}
    updated = send(admin, "PUT", closing_path, patch)
    assert updated.status_code == 200 and updated.json()["revision"] == closing["revision"] + 1
    assert updated.json()["data"]["price"] == "3000000.00"
    valuation = send(replacement, "POST", capture_path, {
        "action": "valuation", "revision": moved.json()["revision"], "valuation": "2850000",
    })
    assert valuation.status_code == 200
    assert valuation.json()["valuation"] == "2850000" and valuation.json()["status"] == "approved"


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
