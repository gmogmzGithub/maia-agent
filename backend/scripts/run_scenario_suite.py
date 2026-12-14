"""Collect the complete backend suite, run it, and verify the scenario evidence."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


def main():
    backend = Path(__file__).resolve().parents[1]
    manifest = backend.parent / "docs/testing/escenarios-externos.json"
    env = os.environ.copy()
    env.pop("PYTEST_ADDOPTS", None)
    pytest_args = [
        "-p",
        "scripts.scenario_collection",
        "-o",
        "addopts=",
        "-o",
        f"junit_suite_name={uuid4().hex}",
        "tests",
    ]

    def run(*args):
        subprocess.run([sys.executable, *args], cwd=backend, env=env, check=True)

    with TemporaryDirectory(prefix="maia-scenarios-") as directory:
        collection = str(Path(directory) / "collection.json")
        report = str(Path(directory) / "junit.xml")
        run(
            "-m",
            "pytest",
            *pytest_args,
            "--collect-only",
            "-qq",
            "--scenario-collection",
            collection,
        )
        run("-m", "coverage", "run", "-m", "pytest", *pytest_args, "-q", "--junitxml", report)
        run("scripts/check_external_scenarios.py", str(manifest), report, collection)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.returncode)
