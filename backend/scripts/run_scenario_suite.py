"""Collect the complete backend suite, run it, and verify the scenario evidence."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


def revision_evidence(repo, evidence_dir):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo)

    changed = git("diff", "--name-only", "--no-renames", "-z", "HEAD")
    added = git("ls-files", "--others", "--exclude-standard", "-z")
    manifest = {}
    for name in sorted(set((changed + added).decode("utf-8", "surrogateescape").split("\0")) - {""}):
        path = repo / name
        if path.is_relative_to(evidence_dir) or any(part.casefold().startswith(".env") for part in Path(name).parts):
            continue
        if path.is_symlink():
            manifest[name] = {"symlink_sha256": hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()}
        elif path.is_file():
            with path.open("rb") as source:
                manifest[name] = {"sha256": hashlib.file_digest(source, "sha256").hexdigest(),
                                  "executable": bool(path.stat().st_mode & 0o111)}
        else:
            manifest[name] = None
    return {"head": git("rev-parse", "HEAD").decode().strip(), "local_changes": manifest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, help="Conserva los resultados en un directorio nuevo")
    evidence_dir = parser.parse_args().evidence_dir
    backend = Path(__file__).resolve().parents[1]
    repo = backend.parent
    manifest = repo / "docs/testing/escenarios-externos.json"
    env = os.environ.copy()
    env.pop("PYTEST_ADDOPTS", None)
    env["PYTHON_DOTENV_DISABLED"] = "1"
    run_id = uuid4().hex
    pytest_args = [
        "-p",
        "scripts.scenario_collection",
        "-o",
        "addopts=",
        "-o",
        f"junit_suite_name={run_id}",
        "tests",
    ]

    def run(*args, **options):
        return subprocess.run([sys.executable, *args], cwd=backend, env=env, **options)

    if evidence_dir is not None:
        evidence_dir = evidence_dir.resolve()
        evidence_dir.mkdir(parents=True)

    workspace = nullcontext(evidence_dir) if evidence_dir is not None else TemporaryDirectory(prefix="maia-scenarios-")
    with workspace as directory:
        target = Path(directory)
        collection, report = str(target / "collection.json"), str(target / "junit.xml")
        if evidence_dir is not None:
            snapshot = target / "matrix.json"
            shutil.copyfile(manifest, snapshot)
            manifest = snapshot
            revision = revision_evidence(repo, target)
            (target / "run.json").write_text(json.dumps({
                "run_id": run_id, "source": revision, "python": platform.python_version(),
                "system": platform.system(), "architecture": platform.machine(),
                "pytest_args": pytest_args,
            }, indent=2) + "\n", encoding="utf-8")

        run(
            "-m",
            "pytest",
            *pytest_args,
            "--collect-only",
            "-qq",
            "--scenario-collection",
            collection,
            check=True,
        )
        tests = run("-m", "coverage", "run", "-m", "pytest", *pytest_args, "-q", "--junitxml", report,
                    check=False)
        if not Path(report).exists():
            tests.check_returncode()
        verdict = run("scripts/check_external_scenarios.py", str(manifest), report, collection,
                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(verdict.stdout, end="")
        if evidence_dir is not None:
            (target / "scenario-check.txt").write_text(verdict.stdout, encoding="utf-8")
            run("-m", "coverage", "json", "-o", str(target / "coverage.json"), check=True)
            if revision_evidence(repo, target) != revision:
                raise ValueError("El árbol de trabajo cambió durante la ejecución")
        verdict.check_returncode()
        tests.check_returncode()


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
