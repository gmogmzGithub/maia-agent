import uuid
from datetime import timedelta

import pytest
from django.core.exceptions import ValidationError
from django.test import Client
from django.utils import timezone

from datalayer.easybroker import connections, imports, schemas, sync
from datalayer.models import AccountThrottle, PhysicalProperty, Property
from tests.test_easybroker import approve, connection, detail, drain  # noqa: F401
from tests.test_easybroker import team as team
from tests.test_http_workflows import send

pytestmark = pytest.mark.django_db(transaction=True)


def test_easybroker_configuration_http_lifecycle_keeps_keys_private(team):
    client = Client()
    client.force_login(team[0])
    value = {
        "request_id": str(uuid.uuid4()),
        "name": "Cuenta autorizada",
        "environment": "sandbox",
        "advisor_id": team[2].pk,
        "key": "test-private-key",
    }
    response = send(client, "POST", "/api/crm/easybroker/connections", value)
    assert response.status_code == 201, response.content
    row = response.json()
    path = f"/api/crm/easybroker/connections/{row['id']}"
    assert "test-private-key" not in str(row)
    assert client.get("/api/crm/easybroker/connections").json()["items"][0]["id"] == row["id"]
    request = {"request_id": str(uuid.uuid4()), "revision": row["revision"]}
    response = send(client, "POST", path + "/sync", request)
    assert response.status_code == 202
    assert send(client, "POST", path + "/sync", request).json() == response.json()
    assert client.get("/api/crm/easybroker/runs/" + response.json()["id"]).status_code == 200
    for action, extra in [
        ("configure", {"name": "Nombre revisado", "advisor_id": team[2].pk}),
        ("credential", {"key": "replacement-key"}),
        ("disconnect", {}),
        ("reconnect", {}),
    ]:
        payload = {
            "request_id": str(uuid.uuid4()),
            "revision": row["revision"],
            "action": action,
            **extra,
        }
        response = send(client, "POST", path + "/actions", payload)
        assert response.status_code == 200, response.content
        row = response.json()
        assert send(client, "POST", path + "/actions", payload).json() == row
    assert (
        send(
            client,
            "POST",
            path + "/actions",
            {"request_id": str(uuid.uuid4()), "revision": 0, "action": "disconnect"},
        ).status_code
        == 409
    )
    assert client.get("/api/crm/easybroker/runs/" + str(uuid.uuid4())).status_code == 404
    other = Client()
    other.force_login(team[1])
    assert (
        send(
            other,
            "POST",
            path + "/actions",
            {"request_id": str(uuid.uuid4()), "revision": row["revision"], "action": "disconnect"},
        ).status_code
        == 403
    )


def test_import_http_list_detail_and_unlink_preserve_review_history(team):
    conn = connection(team)
    listing = drain(conn, detail())
    prop = approve(team, listing)
    client = Client()
    client.force_login(team[0])
    assert (
        client.get("/api/crm/easybroker/imports", {"connection_id": str(conn.pk)}).json()["count"]
        == 1
    )
    assert client.get("/api/crm/easybroker/imports", {"attention": "1"}).status_code == 200
    path = f"/api/crm/easybroker/imports/{listing.pk}"
    row = client.get(path).json()
    assert row["history"]
    link = row["links"][0]
    response = send(
        client,
        "POST",
        path + "/actions",
        {
            "action": "unlink",
            "request_id": str(uuid.uuid4()),
            "revision": row["revision"],
            "reason": "Retirar fuente de prueba",
            "link_id": link["id"],
        },
    )
    assert response.status_code == 200, response.content
    prop.refresh_from_db()
    assert not prop.published
    assert not response.json()["links"]


@pytest.mark.parametrize("key", [None, "", "has space", "x" * 1025])
def test_easybroker_credential_validation_rejects_unusable_keys(key):
    with pytest.raises(ValidationError):
        connections.encrypt(key)


def test_easybroker_corrupt_cipher_does_not_expose_credential(team, settings):
    conn = connection(team)
    conn.encrypted_key = "invalid"
    with pytest.raises(ValidationError, match="Reconecta"):
        connections.decrypt(conn)
    settings.EASYBROKER_ENCRYPTION_KEY = "invalid"
    with pytest.raises(ValidationError, match="cifrado"):
        connections.cipher()


@pytest.mark.parametrize("state", ["disconnected", "stale", "invalid_mapping", "wrong_operation"])
def test_approval_requires_current_compatible_source(team, state):
    conn = connection(team)
    listing = drain(conn, detail())
    if state == "disconnected":
        conn.enabled = False
        conn.save()
    elif state == "stale":
        listing.checked_at = timezone.now() - timedelta(days=2)
        listing.save()
    elif state == "invalid_mapping":
        listing.facts = {**listing.facts, "property_type": "Unknown"}
        listing.save()
    else:
        listing.facts = {**listing.facts, "operations": []}
        listing.save()
    with pytest.raises(ValidationError):
        approve(team, listing)
    assert not Property.objects.exists()


def test_linking_source_does_not_change_local_operation_or_identity(team):
    conn = connection(team)
    listing = drain(conn, detail())
    prop = Property.objects.create(
        title="Oferta propia",
        kind="house",
        operation="rent",
        price=12000,
        municipality="Zapopan",
        neighborhood="Centro",
        physical_property=PhysicalProperty.objects.create(),
    )

    def link():
        listing.refresh_from_db()
        return schemas.Link(
            action="link",
            request_id=uuid.uuid4(),
            revision=listing.revision,
            operation="sale",
            offer_id=prop.pk,
            reason="Mismo anuncio confirmado",
        )

    with pytest.raises(ValidationError, match="operación"):
        imports.review(team[0], listing.pk, link())
    prop.operation = "sale"
    prop.save()
    listing.physical_property = PhysicalProperty.objects.create()
    listing.save()
    with pytest.raises(ValidationError, match="inmuebles"):
        imports.review(team[0], listing.pk, link())


def test_sync_refuses_disabled_or_stale_runs_and_recovers_expired_lease(team):
    conn = connection(team)
    run = conn.runs.get()
    conn.enabled = False
    conn.save()
    with pytest.raises(ValidationError):
        sync.request_sync(conn.pk)
    assert sync.claim(run.pk) is None
    conn.enabled = True
    conn.save()
    run = sync.request_sync(conn.pk)
    AccountThrottle.objects.filter(key="easybroker-global").delete()
    batch = sync.claim(run.pk)
    assert batch is not None
    assert sync.claim(run.pk) is None
    sync.maintain()
    run.refresh_from_db()
    assert run.status == "running"
