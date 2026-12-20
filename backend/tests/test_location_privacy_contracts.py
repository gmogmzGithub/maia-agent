from datetime import timedelta

import httpx
import pytest
from django.core.exceptions import ValidationError
from django.test import Client
from django.utils import timezone

from datalayer import google_locations as locations
from datalayer.capture_catalog import CONTRACT_VERSION
from datalayer.captures import accept
from datalayer.inventory import managed_property, set_publication
from datalayer.models import GoogleLocation, Property
from datalayer.public_inventory import public_property
from tests.test_capture import approved  # noqa: F401
from tests.test_capture import owner as owner
from tests.test_google_locations import google as google  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_anonymous_visitor_cannot_read_a_private_map_point(owner):
    location = GoogleLocation.objects.create(
        owner=owner, expires_at=timezone.now() + timedelta(days=1), latitude=20, longitude=-103
    )
    result = Client().get(f"/api/location/points/{location.pk}")
    assert result.status_code == 401
    assert "location" not in result.json()


def test_public_listing_keeps_the_pin_without_the_street_address():
    point = {"latitude": 20.75, "longitude": -103.45, "approximate": False}
    address = "Calle de prueba 123"
    property = Property.objects.create(
        title="Casa de prueba", operation="rent", kind="house", price=100,
        public_address=address, public_location=point,
    )

    published = public_property(property)
    assert published["public_location"] == point
    assert published["public_address"] == ""
    assert managed_property(property)["public_address"] == address


def test_locations_reject_non_mexican_addresses_and_expired_references(owner):
    with pytest.raises(ValidationError, match="México"):
        locations.components({"addressComponents": [{"types": ["country"], "shortText": "US"}]})
    row = GoogleLocation.objects.create(
        owner=owner, expires_at=timezone.now() - timedelta(seconds=1), latitude=20, longitude=-103
    )
    with pytest.raises(ValidationError, match="Confirma nuevamente"):
        locations.validate_reference(owner, {"location_ref": str(row.pk)}, complete=True)
    assert (
        locations.public_point(
            Property.objects.create(
                title="Sin captación", operation="rent", kind="house", price=100
            )
        )
        is None
    )


def test_exact_public_location_and_approximate_zone_keep_separate_facts(owner, google):
    capture, _ = approved(owner)
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    point = GoogleLocation.objects.create(
        owner=owner,
        expires_at=timezone.now() + timedelta(days=1),
        latitude=20.75,
        longitude=-103.45,
    )
    capture.data = {
        **capture.data,
        "location_ref": str(point.pk),
        "latitude": None,
        "longitude": None,
    }
    capture.exact_location_approved = True
    capture.save()
    set_publication(capture.property_id, True)
    capture.property.refresh_from_db()
    result = locations.public_point(capture.property)
    assert result == {
        "latitude": 20.75, "longitude": -103.45, "approximate": False,
        "expires_at": point.expires_at.isoformat(),
    }
    capture.exact_location_approved = False
    capture.save()
    first = locations.public_point(capture.property)
    second = locations.public_point(capture.property)
    assert first == second and first["approximate"] is True
    assert len([url for url, _ in google if url.endswith("places:searchText")]) == 1


def test_missing_google_configuration_does_not_attempt_refresh(owner, settings):
    settings.GOOGLE_MAPS_BROWSER_KEY = ""
    settings.GOOGLE_MAPS_SERVER_KEY = ""
    with pytest.raises(locations.LocationUnavailable):
        locations.google_details("test")
    row = GoogleLocation.objects.create(
        owner=owner, latitude=20, longitude=-103, expires_at=timezone.now() - timedelta(seconds=1)
    )
    locations.maintain()
    row.refresh_from_db()
    assert row.latitude is None and row.longitude is None


def test_google_failure_and_empty_zone_results_preserve_manual_fallback(
    owner, settings, monkeypatch
):
    settings.GOOGLE_MAPS_BROWSER_KEY = "test"
    settings.GOOGLE_MAPS_SERVER_KEY = "test"
    real_client = httpx.Client
    monkeypatch.setattr(
        locations.httpx,
        "Client",
        lambda **kwargs: real_client(
            transport=httpx.MockTransport(lambda r: httpx.Response(503, json={}))
        ),
    )
    with pytest.raises(locations.LocationUnavailable, match="localizar"):
        locations.google_details("test")
