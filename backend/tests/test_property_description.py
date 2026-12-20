import json
from types import SimpleNamespace
from unittest.mock import Mock

from django.test import Client

from datalayer.models import Capture, Property
from harness.property_description import description_facts, suggest_description

PATH = "/api/capture/description-suggestion"


def test_one_measure_is_reported_without_adding_details(monkeypatch):
    model = Mock()
    monkeypatch.setattr("harness.property_description.anthropic.Anthropic", model)
    apartment = description_facts({"kind": "apartment", "bedrooms": 1})
    land = description_facts({"kind": "land", "land_m2": 230})

    assert suggest_description(apartment) == "Departamento con 1 recámara."
    assert suggest_description(land) == "Terreno de 230 m²."
    model.assert_not_called()


def test_guest_gets_a_draft_without_saving_or_sending_private_fields(settings, monkeypatch):
    settings.ANTHROPIC_API_KEY = "synthetic-test-key"
    suggested = "El jardín privado te da un lugar para desayunar al aire libre."
    model = Mock()
    model.messages.create.return_value = SimpleNamespace(
        stop_reason="end_turn", content=[SimpleNamespace(type="text", text=suggested)]
    )
    monkeypatch.setattr("harness.property_description.anthropic.Anthropic", Mock(return_value=model))
    client = Client(enforce_csrf_checks=True)
    data = {
        "kind": "house", "bedrooms": "2", "bathrooms": "", "furnished": None,
        "amenities": ["Jardín privado", "Jardín privado", "Amenidad inventada"],
        "description": "Patio pavimentado", "internal_notes": "Nota interna",
        "private_address": "Domicilio reservado", "phone": "Teléfono privado",
    }
    assert client.post(PATH, data, content_type="application/json").status_code == 403
    token = client.get("/api/session").json()["csrf_token"]
    response = client.post(PATH, data, content_type="application/json", HTTP_X_CSRFTOKEN=token)
    assert response.status_code == 200
    assert response.json() == {"description": suggested}
    sent = model.messages.create.call_args.kwargs
    assert json.loads(sent["messages"][0]["content"]) == {
        "recámaras": "2", "amenidades": ["Jardín privado"],
        "borrador": "Patio pavimentado", "tipo de inmueble": "Casa",
    }
    assert "tools" not in sent
    model.close.assert_called_once()
    assert not Capture.objects.exists()
    assert not Property.objects.exists()


def test_requires_property_details_and_reports_missing_provider(client, settings, monkeypatch):
    settings.ANTHROPIC_API_KEY = ""
    generate = Mock()
    monkeypatch.setattr("api.property_description.suggest_description", generate)

    assert client.get(PATH).status_code == 405
    invalid = client.post(PATH, {"kind": "house", "area_m2": "NaN"}, content_type="application/json")
    assert invalid.status_code == 422
    unavailable = client.post(PATH, {"kind": "house", "bedrooms": 2}, content_type="application/json")
    assert unavailable.status_code == 503
    generate.assert_not_called()


def test_suggestions_are_throttled_before_calling_provider(client, settings, monkeypatch):
    settings.ANTHROPIC_API_KEY = "synthetic-test-key"
    generate = Mock(return_value="La casa tiene dos recámaras.")
    monkeypatch.setattr("api.property_description.suggest_description", generate)
    data = {"kind": "house", "bedrooms": 2}
    for _ in range(12):
        assert client.post(PATH, data, content_type="application/json").status_code == 200
    assert client.post(PATH, data, content_type="application/json").status_code == 429
    assert generate.call_count == 12
