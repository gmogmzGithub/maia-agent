"""Check conversation creation through the website proxy, including CSRF and cookies."""

import argparse
import os

import httpx
from website_entries import IOS_ROUTES, check_website_entries, inventory_sample_id

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--ios", "--iphone", action="store_true", help="Verify the browser and iOS entry points before creating a conversation.")
args = parser.parse_args()

with httpx.Client(
    base_url=os.environ.get("WEBSITE_URL", "http://localhost:3000"),
    follow_redirects=True,
) as client:
    if args.ios:
        def read_entry(path):
            response = client.get(path, follow_redirects=False)
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError(f"{path} devolvió HTTP {response.status_code}.")
            return response.content

        inventory = client.get("/api/properties", params={"limit": 1})
        inventory.raise_for_status()
        check_website_entries(
            read_entry, ios_routes=IOS_ROUTES, check_subroutes=True,
            property_id=inventory_sample_id(inventory.json()),
        )
        print("OK: entradas de navegador y iOS separadas en el dominio de despliegue.")

    session = client.get("/api/session")
    session.raise_for_status()
    response = client.post(
        "/api/conversations",
        json={},
        headers={"X-CSRFToken": session.json()["csrf_token"]},
    )
    print(f"POST /api/conversations: HTTP {response.status_code}")
    assert not response.history, "La ruta API no debe redirigir el POST."
    assert response.status_code == 200, "No se pudo crear la conversación."
    conversation_id = response.json()["id"]
    restored = client.get(f"/api/conversations/{conversation_id}")
    restored.raise_for_status()
    assert restored.json()["id"] == conversation_id
    print("OK: creación y lectura de conversación mediante el website.")
