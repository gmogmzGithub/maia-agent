"""Scenario coverage must be tied to executed tests, never a checked checkbox."""

import json
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest


def run_gate(tmp_path, rows, junit, *, expected=None, run_id="run-a", journeys=None):
    manifest = tmp_path / "matrix.json"
    report = tmp_path / "junit.xml"
    manifest.write_text(json.dumps({
        "scenarios": rows,
        "journeys": {"Lab": [row["id"] for row in rows]} if journeys is None else journeys,
    }))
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
    rows = [{"id": "WA-01", "critical": True, "tests": ["tests/test_a.py::test_send"],
             "required_variants": [f"tests/test_a.py::test_send[{case}]" for case in ("first", "second")]}]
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


def test_critical_variant_missing_from_both_collection_and_results_cannot_pass(tmp_path):
    rows = [{
        "id": "F2-01", "critical": True, "tests": ["tests/test_a.py::test_recovery"],
        "required_variants": [
            "tests/test_a.py::test_recovery[live]",
            "tests/test_a.py::test_recovery[interrupted]",
        ],
    }]
    report = '<testsuites><testsuite><testcase classname="tests.test_a" name="test_recovery[live]"/></testsuite></testsuites>'
    result = run_gate(tmp_path, rows, report)
    assert result.returncode == 1
    assert "test_recovery[interrupted]" in result.stderr


def test_each_journey_reports_its_own_evidence(tmp_path):
    rows = [
        {"id": "A", "critical": True, "tests": ["tests/test_a.py::test_first"]},
        {"id": "B", "critical": False, "tests": ["tests/test_a.py::test_second"]},
        {"id": "C", "critical": True, "tests": ["tests/test_a.py::test_third"]},
    ]
    report = (
        '<testsuites><testsuite><testcase classname="tests.test_a" name="test_first"/>'
        '<testcase classname="tests.test_a" name="test_second"><skipped/></testcase>'
        '<testcase classname="tests.test_a" name="test_third"/></testsuite></testsuites>'
    )
    result = run_gate(tmp_path, rows, report, journeys={"Captación": ["A", "B"], "Visitas": ["C"]})
    assert result.returncode == 1
    assert "Captación: 1/2 (50.00%), críticos 1/1" in result.stdout
    assert "Visitas: 1/1 (100.00%), críticos 1/1" in result.stdout


@pytest.mark.parametrize(
    "journeys",
    [{}, {"Captación": ["A", "A"]}, {"Captación": ["A", "unknown"]}, {"Captación": []}, {"Visitas": ["B"]}],
)
def test_scenarios_and_journeys_must_account_for_each_other(tmp_path, journeys):
    result = run_gate(
        tmp_path,
        [{"id": "A", "critical": True, "tests": ["tests/test_a.py::test_first"]}],
        '<testsuites><testsuite><testcase classname="tests.test_a" name="test_first"/></testsuite></testsuites>',
        journeys=journeys,
    )
    assert result.returncode == 1
    assert "recorrido" in result.stderr.lower()


def test_a_passing_critical_parameter_must_be_named_in_the_manifest(tmp_path):
    rows = [{"id": "A", "critical": True, "tests": ["tests/test_a.py::test_first"],
             "required_variants": ["tests/test_a.py::test_first[known]"]}]
    result = run_gate(
        tmp_path, rows,
        '<testsuites><testsuite><testcase classname="tests.test_a" name="test_first[known]"/>'
        '<testcase classname="tests.test_a" name="test_first[extra]"/></testsuite></testsuites>',
    )
    assert result.returncode == 1
    assert "test_first[extra]" in result.stderr


def test_failure_outside_the_matrix_still_blocks_an_otherwise_green_journey(tmp_path):
    rows = [{"id": "A", "critical": True, "tests": ["tests/test_a.py::test_first"]}]
    result = run_gate(
        tmp_path, rows,
        '<testsuites><testsuite><testcase classname="tests.test_a" name="test_first"/>'
        '<testcase classname="tests.test_a" name="test_unmapped"><failure/></testcase>'
        '</testsuite></testsuites>',
    )
    assert result.returncode == 1
    assert "Lab: 1/1 (100.00%), críticos 1/1" in result.stdout
    assert "test_unmapped" in result.stderr
