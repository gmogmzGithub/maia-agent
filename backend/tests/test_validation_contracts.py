"""Public input contracts reject ambiguous or private facts before any writes."""

import uuid
from decimal import Decimal

import pytest
from pydantic import ValidationError

from datalayer.capture_schemas import CaptureData
from datalayer.closing_schemas import Characteristics, ClosingData
from datalayer.easybroker.normalization import mapped, normalize, number, public_id, timestamp
from datalayer.schemas import PropertyInput, ReplyPart, ReplyProposal, SearchCriteria


@pytest.mark.parametrize(
    "value",
    [
        {"kind": "unknown"},
        {"kind": "house", "subtype": "invalid"},
        {"state": "invalid"},
        {"month": 6},
        {"day": 12},
        {"year": 2023, "month": 2, "day": 30},
        {"charges_status": "itemized"},
        {
            "charges_status": "none",
            "charges": [{"concept": "Mantenimiento", "amount": "500", "currency": "MXN"}],
        },
        {"interior_applicable": False, "interior_number": "2"},
    ],
)
def test_closing_facts_reject_inconsistent_input(value):
    with pytest.raises(ValidationError):
        ClosingData.model_validate(value)


@pytest.mark.parametrize(
    "value",
    [
        {"condition": "invalid"},
        {"amenities": ["invalid"]},
        {"not_applicable": ["bedrooms"], "bedrooms": 1},
        {"age_type": "new", "age_years": 5},
    ],
)
def test_historical_characteristics_preserve_unknown_and_not_applicable(value):
    with pytest.raises(ValidationError):
        Characteristics.model_validate(value)


def test_closing_missing_fields_distinguish_urban_rural_and_known_values():
    assert {"street", "exterior_number", "interior_applicable"} <= set(
        ClosingData().missing_required()
    )
    assert "interior_number" in ClosingData(interior_applicable=True).missing_required()
    assert "street" not in ClosingData(address_text="Domicilio completo").missing_required()
    assert {"rural_identification", "rural_reference"} <= set(
        ClosingData(address_mode="rural").missing_required()
    )
    assert "private_m2" in ClosingData(kind="apartment").missing_characteristics()
    assert (
        "characteristics.bedrooms"
        not in ClosingData(
            characteristics={"not_applicable": ["bedrooms"]}
        ).missing_characteristics()
    )
    assert (
        "characteristics.age_years"
        not in ClosingData(characteristics={"age_type": "new"}).missing_characteristics()
    )


@pytest.mark.parametrize(
    "value",
    [
        {"kind": "unknown"},
        {"kind": "house", "subtype": "invalid"},
        {"state": "invalid"},
        {"condition": "invalid"},
        {"amenities": ["invalid"]},
        {"is_presale": True, "operation": "rent"},
        {"latitude": 20},
        {"location_ref": str(uuid.uuid4()), "latitude": 20, "longitude": -103},
        {"videos": ["http://example.test/video"]},
        {"tours": ["https://name:secret@example.test/"]},
        {"videos": ["https://"]},
        {"videos": ["https://example.test/" + "a" * 2000]},
    ],
)
def test_capture_input_validates_catalog_privacy_and_links(value):
    with pytest.raises(ValidationError):
        CaptureData.model_validate(value)


@pytest.mark.parametrize(
    "change,expected",
    [
        ({"name": ""}, "Completa nombre"),
        ({"location_mode": "reference", "kind": "house"}, "referencia corresponde"),
        ({"location_mode": "reference", "kind": "land"}, "referencia escrita"),
        ({"neighborhood": ""}, "Completa colonia"),
        ({"phone_confirmed": False}, "teléfono"),
        ({"location_ref": str(uuid.uuid4())}, "confirma los datos"),
        ({"age_type": "years"}, "antigüedad"),
    ],
)
def test_capture_submission_requires_explicit_complete_facts(change, expected):
    value = {
        "name": "Propietario",
        "municipality": "Zapopan",
        "price": "32000",
        "neighborhood": "Centro",
        "private_address": "Calle 1",
        "phone_confirmed": True,
        **change,
    }
    with pytest.raises(ValueError, match=expected):
        CaptureData(**value).check_complete()


@pytest.mark.parametrize(
    "value",
    [
        {"state": "", "private_data": {"private_address": "Calle 1"}},
        {"state": "Jalisco", "private_data": {"location_mode": "address"}},
        {"state": "Jalisco", "private_data": {"location_mode": "reference"}},
    ],
)
def test_published_properties_require_private_location_review(value):
    with pytest.raises(ValidationError):
        PropertyInput(
            title="Casa",
            operation="sale",
            kind="house",
            municipality="Zapopan",
            neighborhood="Centro",
            price="3200000",
            published=True,
            **value,
        )


@pytest.mark.parametrize(
    "value",
    [
        {"kind": "text", "text": " "},
        {"kind": "text", "text": "Hola", "property_ids": [1]},
        {"kind": "properties"},
        {"kind": "properties", "property_ids": [1], "text": "extra"},
        {"kind": "visit"},
        {"kind": "visit", "proposal_id": str(uuid.uuid4()), "text": "extra"},
        {"kind": "contact", "text": "extra"},
    ],
)
def test_agent_reply_blocks_cannot_mix_text_facts_and_controls(value):
    with pytest.raises(ValidationError):
        ReplyPart.model_validate(value)


@pytest.mark.parametrize(
    "blocks",
    [
        [{"kind": "properties", "property_ids": [1]}],
        [{"kind": "text", "text": "Opciones"}, {"kind": "properties", "property_ids": [1, 1]}],
        [{"kind": "text", "text": "Opciones"}, {"kind": "contact"}, {"kind": "contact"}],
    ],
)
def test_agent_reply_requires_text_unique_properties_and_one_control(blocks):
    with pytest.raises(ValidationError):
        ReplyProposal(blocks=blocks, continuity={"purpose": "Atender"})


def test_budget_limits_are_ordered():
    with pytest.raises(ValidationError):
        SearchCriteria(min_price="5000", max_price="1000")
    assert SearchCriteria(min_price="1000", max_price="5000").max_price == Decimal("5000")


@pytest.mark.parametrize(
    "value", [None, True, "NaN", "Infinity", "-1", "0", "1000000000000", "1.001", "nonsense"]
)
def test_imported_numeric_facts_never_invent_valid_amounts(value):
    assert number(value) is None


@pytest.mark.parametrize("value", [None, 4, "", "2026-01-01", "invalid"])
def test_imported_timestamp_requires_explicit_timezone(value):
    with pytest.raises(ValueError, match="invalid_timestamp"):
        timestamp(value)


@pytest.mark.parametrize("value", [None, 5, "", "has space", "x" * 41])
def test_imported_identifier_is_bounded_and_unambiguous(value):
    with pytest.raises(ValueError, match="invalid_public_id"):
        public_id(value)


def raw_listing(**values):
    return {
        "public_id": "EB-TEST",
        "updated_at": "2026-12-01T12:00:00Z",
        "location": {"show_exact_location": False},
        "operations": [{"type": "sale", "amount": 3200000, "currency": "MXN", "unit": "total"}],
        "show_prices": True,
        **values,
    }


@pytest.mark.parametrize(
    "changes,error",
    [
        ({"location": None}, "incomplete_detail"),
        ({"operations": [{}] * 21}, "invalid_operations"),
        ({"title": {}}, "invalid_fact"),
        ({"features": "pool"}, "invalid_features"),
        ({"features": [{}]}, "invalid_features"),
        ({"location": {}}, "incomplete_privacy"),
        ({"location": {"show_exact_location": False, "street": {}}}, "invalid_location"),
        ({"operations": ["invalid"]}, "invalid_operations"),
        ({"operations": [{"amount": {}}]}, "invalid_operations"),
        ({"description": "a" * 100001}, "detail_too_large"),
        ({"property_images": {}}, "invalid_images"),
        ({"property_images": [{}] * 201}, "invalid_images"),
    ],
)
def test_imported_listing_rejects_invalid_provider_shapes(changes, error):
    with pytest.raises(ValueError, match=error):
        normalize(raw_listing(**changes))


def test_imported_photos_allow_only_public_https_without_credentials():
    result, photos = normalize(
        raw_listing(
            property_images=[
                None,
                {"url": 5},
                {"url": "http://example.test/a"},
                {"url": "https://x:y@example.test/a"},
                {"url": "https://example.test/a"},
            ]
        )
    )
    assert photos == ["https://example.test/a"]
    assert result["location"] == {"show_exact_location": False}


@pytest.mark.parametrize(
    "changes,geography,expected",
    [
        ({"operations": []}, {}, "ambiguous_or_missing_operation"),
        ({"property_type": "Unknown"}, {}, "unsupported_property_type"),
        ({"property_type": "Casa"}, {}, "geography_review_required"),
        ({"construction_size": "bad"}, {}, "invalid_construction_size"),
        ({"lot_size": -2}, {}, "invalid_lot_size"),
        ({"bedrooms": 101}, {}, "invalid_bedrooms"),
        ({"bathrooms": "bad"}, {}, "invalid_bathrooms"),
        ({"parking_spaces": "bad"}, {}, "invalid_parking_spaces"),
        (
            {"operations": [{"type": "sale", "amount": 5, "currency": "EUR", "unit": "m2"}]},
            {},
            "unsupported_currency",
        ),
        (
            {"operations": [{"type": "sale", "amount": "bad", "currency": "MXN", "unit": "total"}]},
            {},
            "invalid_amount",
        ),
    ],
)
def test_imported_mapping_surfaces_review_reasons(changes, geography, expected):
    _, issues = mapped(raw_listing(**changes), "sale", geography)
    assert expected in issues
