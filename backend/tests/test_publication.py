import json
from xml.etree.ElementTree import fromstring

import pytest
from django.test import Client

from datalayer.models import Property
from tests.test_increment import browser
from tests.test_prospects import staff_browser

pytestmark = pytest.mark.django_db(transaction=True)


def test_discovery_uses_the_public_inventory_and_configured_url(settings):
    settings.PUBLIC_BASE_URL = "https://maia.invalid"
    prop = make_property()
    guest, _ = browser()
    namespace = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    property_url = f"https://maia.invalid/propiedades/{prop.pk}"

    sitemap = guest.get("/api/sitemap.xml")
    assert sitemap.headers["Cache-Control"] == "private, no-store"
    assert [node.text for node in fromstring(sitemap.content).findall("s:url/s:loc", namespace)] == [
        "https://maia.invalid/propiedades/casas-en-zapopan",
        property_url,
    ]
    assert b"Sitemap: https://maia.invalid/sitemap.xml" in guest.get("/api/robots.txt").content

    Property.objects.filter(pk=prop.pk).update(published=False)
    assert property_url.encode() not in guest.get("/api/sitemap.xml").content


@pytest.mark.parametrize(
    "path,content_type",
    [
        pytest.param("/api/sitemap.xml", "application/xml; charset=utf-8", id="sitemap"),
        pytest.param("/api/robots.txt", "text/plain; charset=utf-8", id="robots"),
    ],
)
def test_discovery_head_keeps_get_metadata_without_a_body_or_session(path, content_type):
    guest = Client()
    document = guest.get(path)
    metadata = guest.head(path)

    assert document.content
    assert metadata.content == b""
    for response in (document, metadata):
        assert response.status_code == 200
        assert response.headers["Content-Type"] == content_type
        assert response.headers["Cache-Control"] == "private, no-store"
        assert not response.cookies


def test_hidden_local_price_is_absent_from_public_search_and_detail():
    prop = make_property()
    Property.objects.filter(pk=prop.pk).update(price_visible=False)
    guest, _ = browser()
    detail = guest.get(f"/api/properties/{prop.pk}").json()
    catalog = guest.get("/api/properties").json()
    assert detail["price"] is None and detail["currency"] is None
    assert catalog["results"] == [detail]
    assert not guest.get("/api/properties?currency=MXN&max_price=2000000").json()["results"]
    staff, _, _ = staff_browser()
    assert staff.get("/api/crm/properties").json()[0]["price"] == "1500000.00"


def make_property():
    return Property.objects.create(
        title="PRUEBA · Publicación",
        operation="sale",
        kind="land",
        municipality="Zapopan",
        neighborhood="Centro",
        price=1500000,
        internal_notes="Información privada",
        published=True,
    )


def test_publication_action_requires_staff_csrf_and_accepts_only_publication():
    prop = make_property()
    path = f"/api/crm/properties/{prop.pk}/publication"
    guest, headers = browser()
    assert (
        guest.patch(
            path, data=json.dumps({"published": False}), content_type="application/json", **headers
        ).status_code
        == 401
    )
    staff, headers, _ = staff_browser()
    assert (
        staff.patch(
            path, data=json.dumps({"published": False}), content_type="application/json"
        ).status_code
        == 403
    )
    assert (
        staff.patch(
            path,
            data=json.dumps({"published": False, "price": "1"}),
            content_type="application/json",
            **headers,
        ).status_code
        == 422
    )
    prop.refresh_from_db()
    assert prop.published
    assert (
        staff.patch(
            "/api/crm/properties/999999/publication",
            data=json.dumps({"published": False}),
            content_type="application/json",
            **headers,
        ).status_code
        == 404
    )


def test_publication_action_preserves_fields_and_changes_public_visibility():
    prop = make_property()
    staff, headers, _ = staff_browser()
    path = f"/api/crm/properties/{prop.pk}/publication"
    Property.objects.filter(pk=prop.pk).update(
        price=1600000, internal_notes="Actualizada por otro asesor"
    )
    for published in (False, False, True):
        result = staff.patch(
            path,
            data=json.dumps({"published": published}),
            content_type="application/json",
            **headers,
        )
        assert result.status_code == 200 and result.json()["published"] is published
        assert result.json()["price"] == "1600000.00"
        assert result.json()["reference"] == prop.reference
        assert result.json()["internal_notes"] == "Actualizada por otro asesor"
        assert staff.get(f"/api/properties/{prop.pk}").status_code == (200 if published else 404)
        ids = [p["id"] for p in staff.get("/api/properties").json()["results"]]
        assert (prop.pk in ids) is published
