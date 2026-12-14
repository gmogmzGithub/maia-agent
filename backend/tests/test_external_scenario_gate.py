"""Scenario coverage must be tied to executed tests, never a checked checkbox."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest


def run_gate(tmp_path, rows, junit, *, expected=None, run_id="run-a"):
    manifest = tmp_path / "matrix.json"
    report = tmp_path / "junit.xml"
    manifest.write_text(json.dumps({"scenarios": rows}))
    root = ET.fromstring(junit)
    for suite in root.iter("testsuite"):
        suite.set("name", run_id)
    nodes = []
    for case in root.iter("testcase"):
        node = case.get("classname").replace(".", "/") + ".py::" + case.get("name")
        ET.SubElement(
            ET.SubElement(case, "properties"), "property", name="scenario_nodeid", value=node
        )
        nodes.append(node)
    report.write_text(ET.tostring(root, encoding="unicode"))
    collection = tmp_path / "collection.json"
    collection.write_text(
        json.dumps({"run_id": "run-a", "nodeids": nodes if expected is None else expected})
    )
    return subprocess.run(
        [
            sys.executable,
            "scripts/check_external_scenarios.py",
            str(manifest),
            str(report),
            str(collection),
        ],
        capture_output=True,
        text=True,
    )


def test_unexecuted_scenario_is_a_failure(tmp_path):
    result = run_gate(
        tmp_path,
        [
            {
                "id": "WA-01",
                "critical": True,
                "tests": ["tests/test_external_whatsapp.py::test_missing"],
            }
        ],
        '<testsuites><testsuite><testcase classname="tests.test_a" name="test_other"/></testsuite></testsuites>',
    )
    assert result.returncode == 1
    assert "WA-01" in result.stderr


@pytest.mark.parametrize("outcome", ["", "<failure/>", "<skipped/>", "<error/>"])
def test_every_parameterized_case_must_pass(tmp_path, outcome):
    rows = [{"id": "WA-01", "critical": True, "tests": ["tests/test_a.py::test_send"]}]
    junit = (
        '<testsuites><testsuite><testcase classname="tests.test_a" name="test_send[first]"/>'
        f'<testcase classname="tests.test_a" name="test_send[second]">{outcome}</testcase>'
        "</testsuite></testsuites>"
    )
    assert run_gate(tmp_path, rows, junit).returncode == (0 if not outcome else 1)


@pytest.mark.parametrize("missing_critical", [False, True])
def test_ninety_nine_percent_does_not_authorize_omissions(tmp_path, missing_critical):
    rows = [
        {"id": f"S-{i}", "critical": i == 0, "tests": [f"tests/test_a.py::test_case_{i}"]}
        for i in range(100)
    ]
    missing = 0 if missing_critical else 99
    junit = (
        "<testsuites><testsuite>"
        + "".join(
            f'<testcase classname="tests.test_a" name="test_case_{i}">'
            + ("<skipped/>" if i == missing else "")
            + "</testcase>"
            for i in range(100)
        )
        + "</testsuite></testsuites>"
    )
    assert run_gate(tmp_path, rows, junit).returncode == 1


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [{"id": "S", "critical": True, "tests": []}],
        [{"id": "S", "critical": "true", "tests": ["tests/test_a.py::test_send"]}],
        [{"id": "S", "critical": False, "tests": ["tests/test_a.py::test_send"]}],
        [{"id": "S", "critical": True, "tests": ["tests/test_a.py::test_send"]}] * 2,
    ],
)
def test_empty_ambiguous_or_duplicate_matrix_is_rejected(tmp_path, rows):
    assert run_gate(tmp_path, rows, "<testsuites/>").returncode == 1


@pytest.mark.parametrize("report_run", ["run-a", "old-run"])
def test_partial_or_unrelated_run_cannot_pass(tmp_path, report_run):
    rows = [{"id": "WA-01", "critical": True, "tests": ["tests/test_a.py::test_send"]}]
    report = '<testsuites><testsuite><testcase classname="tests.test_a" name="test_send[first]"/></testsuite></testsuites>'
    result = run_gate(
        tmp_path,
        rows,
        report,
        expected=[
            "tests/test_a.py::test_send[first]",
            "tests/test_a.py::test_send[second]",
        ],
        run_id=report_run,
    )
    assert result.returncode == 1
    assert ("test_send[second]" if report_run == "run-a" else "ejecución") in result.stderr
