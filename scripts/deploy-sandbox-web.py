"""Build a selected Git revision and replace only the sandbox website."""

import argparse
import fcntl
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "scripts"))
from website_entries import (
    CONTRACT_FILE,
    IOS_ENTRY,
    IOS_ROUTES,
    LEGACY_IOS_ENTRY,
    check_website_entries,
    inventory_sample_id,
)

STATE = Path.home() / ".local/state/maia-sandbox/web-release.json"
DOCKER = ("docker", "--context", "orbstack")
PROJECT = "maia-incremento1"
LOCAL = "http://127.0.0.1:3000"
PUBLIC = "https://sandbox.elmenlabs.com"
REVISION_LABEL = "org.opencontainers.image.revision"


def output(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def revision_has_file(revision, path):
    if not revision:
        return False
    return subprocess.run(
        ["git", "cat-file", "-e", f"{revision}:{path}"],
        cwd=ROOT, capture_output=True, check=False,
    ).returncode == 0


def release_ios_routes(release):
    if release.get("ios"):
        return IOS_ROUTES
    if "iphone" in release:
        return (LEGACY_IOS_ENTRY,) if release["iphone"] else ()
    revision = release.get("revision")
    if revision_has_file(revision, f"frontend/src/app{IOS_ENTRY}/layout.tsx"):
        return IOS_ROUTES
    if revision_has_file(revision, f"frontend/src/app{LEGACY_IOS_ENTRY}/layout.tsx"):
        return (LEGACY_IOS_ENTRY,)
    return ()


def prepare(ref):
    revision = output("git", "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
    tag = f"{PROJECT}-web:git-{revision}"
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "archive", f"{revision}:frontend"], cwd=ROOT, stdout=archive, check=True)
        archive.seek(0)
        subprocess.run([*DOCKER, "build", "--label", f"{REVISION_LABEL}={revision}", "-t", tag, "-"],
                       stdin=archive, check=True)
    return {"image": output(*DOCKER, "image", "inspect", "-f", "{{.Id}}", tag), "revision": revision}


def installed():
    image = output(*DOCKER, "inspect", "-f", "{{.Image}}", f"{PROJECT}-web-1")
    revision = output(*DOCKER, "image", "inspect", "-f", f'{{{{index .Config.Labels "{REVISION_LABEL}"}}}}', image)
    return {"image": image, "revision": None if revision in {"", "<no value>"} else revision}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


entry_opener = build_opener(NoRedirect)


def get(base, path, *, entry=False):
    request = Request(
        f"{base}{path}",
        headers={"Cache-Control": "no-cache", "User-Agent": "MaiaSandboxSmoke/1.0"},
    )
    open_request = entry_opener.open if entry else urlopen
    with open_request(request, timeout=4) as response:
        if entry and response.status != 200:
            raise ValueError(f"{path} devolvió HTTP {response.status}.")
        return response.read()


def check_website(base, release):
    for attempt in range(8):
        try:
            health = json.loads(get(base, "/api/health"))
            if not isinstance(health, dict) or health.get("ok") is not True:
                raise ValueError("El backend no está listo.")
            ios_routes = release_ios_routes(release)
            check_subroutes = ios_routes == IOS_ROUTES and revision_has_file(release.get("revision"), CONTRACT_FILE)
            if check_subroutes:
                property_id = inventory_sample_id(json.loads(get(base, "/api/properties?limit=1")))
            check_website_entries(
                lambda path: get(base, f"{path}?web-release-check={time.time_ns()}", entry=True),
                ios_routes=ios_routes, check_subroutes=check_subroutes,
                property_id=property_id if check_subroutes else None,
            )
            if not check_subroutes:
                inventory_sample_id(json.loads(get(base, "/api/properties?limit=1")))
            return
        except (OSError, TypeError, ValueError):
            if attempt == 7:
                raise
            time.sleep(1)


def preview(release):
    container = output(*DOCKER, "run", "--rm", "-d", "--network", f"{PROJECT}_default",
                       "-p", "127.0.0.1::3000", "-e", "BACKEND_URL=http://backend:8000",
                       "-e", f"PUBLIC_BASE_URL={PUBLIC}", release["image"])
    try:
        host = output(*DOCKER, "port", container, "3000/tcp").splitlines()[0]
        check_website(f"http://{host}", release)
    finally:
        subprocess.run([*DOCKER, "stop", "-t", "2", container], check=True, stdout=subprocess.DEVNULL)


def write_state(state):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=STATE.parent, delete=False) as file:
        json.dump(state, file, indent=2)
        file.write("\n")
        name = file.name
    os.replace(name, STATE)


def pin(release):
    image = release["image"]
    tag = f"{PROJECT}-web:release-{image.removeprefix('sha256:')}"
    subprocess.run([*DOCKER, "tag", image, tag], check=True)
    return tag


def activate(release):
    tag = pin(release)
    subprocess.run([*DOCKER, "compose", "--env-file", "/dev/null", "-p", PROJECT,
                    "-f", str(ROOT / "compose.web-release.yaml"), "up", "-d", "--no-deps",
                    "--no-build", "--pull", "never", "--wait", "--wait-timeout", "30", "web"],
                   env={**os.environ, "MAIA_WEB_RELEASE_IMAGE": tag, "COMPOSE_IGNORE_ORPHANS": "true"},
                   check=True)
    if installed()["image"] != release["image"]:
        raise RuntimeError("Docker no activó la imagen seleccionada.")
    check_website(LOCAL, release)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("build").add_argument("revision")
    actions.add_parser("apply").add_argument("revision")
    actions.add_parser("rollback")
    actions.add_parser("status")
    args = parser.parse_args()
    if args.action == "build":
        print(json.dumps(prepare(args.revision)))
        return

    STATE.parent.mkdir(parents=True, exist_ok=True)
    with STATE.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = installed()
        recorded = json.loads(STATE.read_text()) if STATE.exists() else {}
        if args.action == "status":
            print(json.dumps({"installed": current, "recorded": recorded}, indent=2))
            return
        if args.action == "apply":
            if recorded.get("pending"):
                parser.error("Hay un despliegue interrumpido. Revisa status y usa rollback para recuperarlo.")
            # New releases serve the canonical iOS entry and the legacy alias.
            candidate = {**prepare(args.revision), "ios": True}
            if candidate["image"] == current["image"]:
                check_website(PUBLIC, candidate)
                return
            preview(candidate)
        else:
            candidate = recorded.get("active" if recorded.get("pending") else "previous")
            if candidate is None:
                parser.error("Todavía no hay una imagen anterior registrada.")
            if recorded.get("pending"):
                activate(candidate)
                check_website(PUBLIC, candidate)
                write_state({"active": candidate, "previous": recorded.get("previous")})
                print(json.dumps(candidate))
                return

        pin(current)
        write_state({"active": current, "previous": recorded.get("previous"), "pending": candidate})
        try:
            activate(candidate)
            check_website(PUBLIC, candidate)
        except (OSError, RuntimeError, TypeError, ValueError, subprocess.CalledProcessError):
            activate(current)
            write_state({"active": current, "previous": recorded.get("previous")})
            raise
        write_state({"active": candidate, "previous": current})
        print(json.dumps(candidate))


if __name__ == "__main__":
    main()
