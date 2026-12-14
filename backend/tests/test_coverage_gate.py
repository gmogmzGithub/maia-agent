"""The merge gate checks each exact percentage, never a rounded combined value."""

import json
import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    "lines,branches,expected", [(93, 90, 0), (100, 100, 0), (92, 100, 1), (100, 89, 1)]
)
def test_gate_requires_both_independent_floors(tmp_path, lines, branches, expected):
    report = {
        "meta": {"branch_coverage": True},
        "files": {"application.py": {}},
        "totals": {
            "covered_lines": lines,
            "num_statements": 100,
            "covered_branches": branches,
            "num_branches": 100,
        },
    }
    path = tmp_path / "coverage.json"
    path.write_text(json.dumps(report))
    result = subprocess.run(
        [sys.executable, "scripts/check_coverage.py", str(path)], capture_output=True, text=True
    )
    assert result.returncode == expected
    assert "Líneas:" in result.stdout and "Ramas:" in result.stdout


@pytest.mark.parametrize(
    "invalid", ["missing_branches", "empty_source", "no_lines", "corrupt_json", "rounded_below"]
)
def test_gate_rejects_incomplete_or_misleading_reports(tmp_path, invalid):
    report = {
        "meta": {"branch_coverage": True},
        "files": {"application.py": {}},
        "totals": {
            "covered_lines": 93,
            "num_statements": 100,
            "covered_branches": 90,
            "num_branches": 100,
        },
    }
    if invalid == "missing_branches":
        report["meta"]["branch_coverage"] = False
    if invalid == "empty_source":
        report["files"] = {}
    if invalid == "no_lines":
        report["totals"]["num_statements"] = 0
    if invalid == "rounded_below":
        report["totals"].update(covered_lines=929999, num_statements=1000000)
    path = tmp_path / "coverage.json"
    path.write_text("invalid" if invalid == "corrupt_json" else json.dumps(report))
    result = subprocess.run(
        [sys.executable, "scripts/check_coverage.py", str(path)], capture_output=True, text=True
    )
    assert result.returncode == 1
