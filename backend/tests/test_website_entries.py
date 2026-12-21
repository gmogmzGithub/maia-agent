import importlib.util
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

RELEASE_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "deploy-sandbox-web.py"
WEB = b"<html><body>Maia</body></html>"
IPHONE = b'<html><meta name="viewport" content="viewport-fit=cover"><div class="iphone-shell"></div></html>'


@pytest.fixture
def release_script(monkeypatch):
    spec = importlib.util.spec_from_file_location("deploy_sandbox_web", RELEASE_SCRIPT)
    module = importlib.util.module_from_spec(spec)
    # The script adds its sibling checks to the import path.
    with monkeypatch.context() as imports:
        imports.syspath_prepend(str(RELEASE_SCRIPT.parent))
        spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "sleep", lambda _: None)
    return module


@pytest.fixture
def website():
    responses = {
        "/": (200, WEB),
        "/iOS": (200, IPHONE),
        "/iphone": (200, IPHONE),
        "/api/health": (200, b'{"ok": true}'),
        "/api/properties": (200, b'{"results": []}'),
    }
    visited = []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?", 1)[0]
            visited.append(path)
            status, body = responses[path]
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Site) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", responses, visited
        finally:
            server.shutdown()
            thread.join()


def test_release_checks_both_entries_and_inventory_proxy(release_script, website):
    origin, _, visited = website
    release_script.check_website(origin, {"ios": True})
    assert visited == ["/api/health", "/", "/iOS", "/iphone", "/api/properties"]


@pytest.mark.parametrize(("path", "status", "body", "error"), [
    ("/iOS", 404, b"", "404"),
    ("/iphone", 404, b"", "404"),
    ("/iphone", 302, b"", "302"),
    ("/iphone", 200, WEB, "pantalla completa"),
    ("/iphone", 200, b'<html><div class="iphone-shell"></div></html>', "pantalla completa"),
    ("/", 200, IPHONE, "entrada de navegador"),
])
def test_release_rejects_wrong_entry(release_script, website, path, status, body, error):
    origin, responses, _ = website
    responses[path] = (status, body)
    with pytest.raises((ValueError, OSError), match=error):
        release_script.check_website(origin, {"ios": True})


def test_rollback_can_verify_a_revision_before_the_iphone_entry(release_script, website):
    origin, responses, visited = website
    responses["/iphone"] = (404, b"")
    release_script.check_website(origin, {"revision": None})
    assert visited == ["/api/health", "/", "/api/properties"]


def test_rollback_can_verify_an_iphone_only_release(release_script, website):
    origin, responses, visited = website
    responses["/iOS"] = (404, b"")
    release_script.check_website(origin, {"iphone": True})
    assert visited == ["/api/health", "/", "/iphone", "/api/properties"]


def test_apply_requires_ios_even_if_the_candidate_has_no_route(release_script, monkeypatch, tmp_path, website):
    origin, responses, _ = website
    responses["/iOS"] = (404, b"")
    state = tmp_path / "web-release.json"
    monkeypatch.setattr(sys, "argv", ["deploy-sandbox-web.py", "apply", "new-release"])
    monkeypatch.setattr(release_script, "STATE", state)
    monkeypatch.setattr(release_script, "installed", lambda: {"image": "current", "revision": None})
    monkeypatch.setattr(release_script, "prepare", lambda _: {"image": "candidate", "revision": None})
    monkeypatch.setattr(release_script, "preview", lambda release: release_script.check_website(origin, release))

    with pytest.raises(OSError, match="404"):
        release_script.main()

    assert not state.exists()


def test_current_release_checks_subroutes_and_sampled_property(release_script, website, monkeypatch):
    origin, responses, visited = website
    monkeypatch.setattr(release_script, "revision_has_file", lambda *_: True)
    contract = json.loads((RELEASE_SCRIPT.parents[1] / release_script.CONTRACT_FILE).read_text())
    routes = [*contract["paths"].values(), f'{contract["propertyRoot"]}/42']
    responses["/api/properties"] = (200, b'{"results": [{"id": 42}]}')
    expected = ["/api/health", "/api/properties", *routes]
    for path in routes:
        responses[path] = (200, WEB)
    for prefix in release_script.IOS_ROUTES:
        for path in routes:
            route = prefix if path == "/" else prefix + path
            responses[route] = (200, IPHONE)
            expected.append(route)
    release = {"ios": True, "revision": "new"}
    release_script.check_website(origin, release)
    assert visited == expected

    responses[f"{release_script.IOS_ENTRY}{contract['paths']['crm']}"] = (200, WEB)
    with pytest.raises(ValueError, match="pantalla completa"):
        release_script.check_website(origin, release)
