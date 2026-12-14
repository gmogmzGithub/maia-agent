"""Require 99% of modeled external scenarios and every critical scenario to pass."""

import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def read_outcomes(junit, collection):
    inventory = json.loads(Path(collection).read_text())
    expected = inventory["nodeids"]
    if (
        not isinstance(expected, list)
        or not expected
        or any(not isinstance(node, str) or "::" not in node for node in expected)
        or len(set(expected)) != len(expected)
    ):
        raise ValueError("La colección esperada está vacía o contiene IDs inválidos.")
    suites = list(ET.parse(junit).getroot().iter("testsuite"))
    if len(suites) != 1 or not inventory["run_id"] or suites[0].get("name") != inventory["run_id"]:
        raise ValueError("El reporte pertenece a otra ejecución.")
    actual = {}
    for case in suites[0].iter("testcase"):
        ids = case.findall("./properties/property[@name='scenario_nodeid']")
        if len(ids) != 1 or ids[0].get("value") in actual:
            raise ValueError("El reporte contiene casos sin ID único.")
        node = ids[0].attrib["value"]
        failed = case.find("failure") is not None or case.find("error") is not None
        actual[node] = (
            "failed" if failed else "skipped" if case.find("skipped") is not None else "passed"
        )
    missing, unexpected = set(expected) - actual.keys(), actual.keys() - set(expected)
    if missing or unexpected:
        raise ValueError(
            f"Colección distinta. Ausentes: {sorted(missing)}. Inesperados: {sorted(unexpected)}."
        )
    if "failed" in actual.values():
        raise ValueError("El reporte contiene pruebas fallidas.")
    outcomes = {}
    for node, status in actual.items():
        outcomes.setdefault(node.split("[", 1)[0], []).append(status == "passed")
    return outcomes


def check(manifest, junit, collection):
    scenarios = json.loads(Path(manifest).read_text())["scenarios"]
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("La matriz no puede estar vacía.")
    outcomes = read_outcomes(junit, collection)
    seen, passed, critical, critical_passed = set(), 0, 0, 0
    for scenario in scenarios:
        key, required, tests = scenario["id"], scenario["critical"], scenario["tests"]
        if not isinstance(key, str) or not key or key in seen or not isinstance(required, bool):
            raise ValueError("Identidad o criticidad inválida en la matriz.")
        seen.add(key)
        if (
            not isinstance(tests, list)
            or not tests
            or any(
                not isinstance(test, str) or not re.fullmatch(r"tests/[\w/]+\.py::test_\w+", test)
                for test in tests
            )
        ):
            raise ValueError(f"{key}: faltan referencias a pruebas completas.")
        if unknown := set(tests) - outcomes.keys():
            raise ValueError(f"{key}: referencias fuera de la colección: {sorted(unknown)}.")
        success = all(all(outcomes[test]) for test in tests)
        passed += success
        critical += required
        critical_passed += required and success
        if not success:
            print(f"FALTA {key}: prueba ausente, omitida o fallida.")
    if not critical:
        raise ValueError("La matriz debe declarar escenarios críticos.")
    print(
        f"Escenarios modelados: {passed}/{len(scenarios)} ({100 * passed / len(scenarios):.2f}%), mínimo 99%."
    )
    print(f"Críticos: {critical_passed}/{critical}, exigido 100%.")
    print("La simulación no acredita aceptación real del proveedor o dispositivo.")
    return (
        0
        if passed * 100 >= len(scenarios) * 99
        and critical_passed == critical
        and passed == len(scenarios)
        else 1
    )


if __name__ == "__main__":
    try:
        result = check(sys.argv[1], sys.argv[2], sys.argv[3])
    except (OSError, ValueError, KeyError, TypeError, IndexError, ET.ParseError) as exc:
        print(f"No se pudo verificar la matriz: {exc}", file=sys.stderr)
        result = 1
    sys.exit(result)
