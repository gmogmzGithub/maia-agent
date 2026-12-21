"""Read-only checks shared by the release and proxy smoke commands."""

import json
from collections.abc import Callable
from pathlib import Path

CONTRACT_FILE = "frontend/website-routes.json"
CONTRACT = json.loads((Path(__file__).resolve().parents[2] / CONTRACT_FILE).read_text())
IOS_ENTRY = CONTRACT["entries"]["ios"]
LEGACY_IOS_ENTRY = CONTRACT["entries"]["legacyIOS"]
IOS_ROUTES = (IOS_ENTRY, LEGACY_IOS_ENTRY)


def inventory_sample_id(inventory: object) -> int | None:
    results = inventory.get("results") if isinstance(inventory, dict) else None
    if not isinstance(results, list):
        raise TypeError("El proxy no devolvió el inventario.")
    if not results:
        return None
    sample = results[0]
    if not isinstance(sample, dict) or type(sample.get("id")) is not int or sample["id"] <= 0:
        raise ValueError("El inventario no devolvió un identificador de propiedad válido.")
    return sample["id"]


def check_website_entries(
    read: Callable[[str], bytes],
    *,
    ios_routes: tuple[str, ...],
    check_subroutes: bool = False,
    property_id: int | None = None,
) -> None:
    """Read HTTP 200 documents without following redirects."""
    paths = list(CONTRACT["paths"].values()) if check_subroutes else [CONTRACT["paths"]["home"]]
    if check_subroutes and property_id is not None:
        paths.append(f'{CONTRACT["propertyRoot"]}/{property_id}')

    for path in paths:
        website = read(path)
        if b"<html" not in website or b'class="iphone-shell"' in website:
            raise ValueError(f"{path} no devolvió la entrada de navegador.")

    for prefix in ios_routes:
        for path in paths:
            url = prefix if path == CONTRACT["paths"]["home"] else f"{prefix}{path}"
            app = read(url)
            if b'class="iphone-shell"' not in app or b"viewport-fit=cover" not in app:
                raise ValueError(f"{url} no devolvió la entrada de pantalla completa.")
