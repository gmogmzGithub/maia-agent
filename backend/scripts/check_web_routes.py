"""Check conversation creation through the website proxy, including CSRF and cookies."""

import argparse
import os

import httpx

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--iphone", action="store_true", help="Verify the browser and iPhone entry points before creating a conversation.")
args = parser.parse_args()

with httpx.Client(
    base_url=os.environ.get("WEBSITE_URL", "http://localhost:3000"),
    follow_redirects=True,
) as client:
    if args.iphone:
        website = client.get("/", follow_redirects=False)
        iphone = client.get("/iphone", follow_redirects=False)
        website.raise_for_status()
        iphone.raise_for_status()
        assert 'class="iphone-shell"' not in website.text, "La portada web usa el contenedor de iPhone."
        assert 'class="iphone-shell"' in iphone.text, "La entrada de iPhone no devolvió su contenedor."
        assert "viewport-fit=cover" in iphone.text, "La entrada de iPhone no ocupa la pantalla completa."
        print("OK: entradas de navegador y iPhone separadas en el dominio de despliegue.")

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
