"""Enforce independent line and branch floors from coverage.py's JSON report."""

import json
import sys
from pathlib import Path


def check(path):
    report = json.loads(Path(path).read_text())
    totals = report["totals"]
    if not report["meta"].get("branch_coverage") or not report["files"]:
        raise ValueError("El reporte debe incluir código de aplicación y cobertura de ramas.")
    passed = True
    for name, covered, total, minimum in [
        ("Líneas", totals["covered_lines"], totals["num_statements"], 93),
        ("Ramas", totals["covered_branches"], totals["num_branches"], 90),
    ]:
        if not total or not 0 <= covered <= total:
            raise ValueError(f"El reporte de {name.lower()} no es válido.")
        percentage = covered * 100 / total
        meets = covered * 100 >= total * minimum
        print(f"{name}: {percentage:.2f}% ({covered}/{total}), mínimo {minimum}%: {'OK' if meets else 'FALTA'}")
        passed = passed and meets
    return 0 if passed else 1


if __name__ == "__main__":
    try:
        result = check(sys.argv[1] if len(sys.argv) > 1 else "coverage.json")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"No se pudo validar la cobertura: {exc}", file=sys.stderr)
        result = 1
    sys.exit(result)
