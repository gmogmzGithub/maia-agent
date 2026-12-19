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
    return actual


def check(manifest, junit, collection):
    matrix = json.loads(Path(manifest).read_text())
    scenarios = matrix["scenarios"]
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("La matriz no puede estar vacía.")
    actual = read_outcomes(junit, collection)
    outcomes, variants_by_test = {}, {}
    for node, status in actual.items():
        test = node.split("[", 1)[0]
        outcomes.setdefault(test, []).append(status == "passed")
        if node != test:
            variants_by_test.setdefault(test, set()).add(node)
    results = {}
    for scenario in scenarios:
        key, required, tests = scenario["id"], scenario["critical"], scenario["tests"]
        if not isinstance(key, str) or not key or key in results or not isinstance(required, bool):
            raise ValueError("Identidad o criticidad inválida en la matriz.")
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
        if "required_variants" in scenario:
            variants = scenario["required_variants"]
            if (
                not isinstance(variants, list)
                or not variants
                or any(
                    not isinstance(node, str)
                    or not re.fullmatch(r"[^\[]+\[.+\]", node)
                    or node.split("[", 1)[0] not in tests
                    for node in variants
                )
                or len(set(variants)) != len(variants)
            ):
                raise ValueError(f"{key}: variantes declaradas inválidas.")
            if absent := set(variants) - actual.keys():
                raise ValueError(f"{key}: variantes obligatorias ausentes: {sorted(absent)}.")
        if required:
            collected = set().union(*(variants_by_test.get(test, ()) for test in tests))
            if undeclared := collected - set(scenario.get("required_variants", ())):
                raise ValueError(f"{key}: variantes críticas sin declarar: {sorted(undeclared)}.")
        success = all(all(outcomes[test]) for test in tests)
        results[key] = (success, required)
        if not success:
            print(f"FALTA {key}: prueba ausente, omitida o fallida.")
    passed = sum(success for success, _ in results.values())
    critical = sum(required for _, required in results.values())
    critical_passed = sum(success and required for success, required in results.values())
    if not critical:
        raise ValueError("La matriz debe declarar escenarios críticos.")
    report_journeys(matrix.get("journeys"), results)
    print(
        f"Escenarios modelados: {passed}/{len(scenarios)} ({100 * passed / len(scenarios):.2f}%), mínimo 99%."
    )
    print(f"Críticos: {critical_passed}/{critical}, exigido 100%.")
    print("La simulación no acredita aceptación real del proveedor o dispositivo.")
    if failed := [node for node, status in actual.items() if status == "failed"]:
        raise ValueError(f"El reporte contiene pruebas fallidas: {failed}.")
    return (
        0
        if passed * 100 >= len(scenarios) * 99
        and critical_passed == critical
        and passed == len(scenarios)
        else 1
    )


def report_journeys(journeys, results):
    if not isinstance(journeys, dict) or not journeys:
        raise ValueError("La matriz debe declarar los recorridos.")
    mapped = set()
    for name, keys in journeys.items():
        if (not name.strip() or not isinstance(keys, list) or not keys
                or any(not isinstance(key, str) or key not in results for key in keys)
                or len(keys) != len(set(keys))):
            raise ValueError(f"Referencias inválidas para el recorrido {name!r}.")
        mapped.update(keys)
    if missing := results.keys() - mapped:
        raise ValueError(f"Escenarios sin recorrido: {sorted(missing)}.")
    for name, keys in journeys.items():
        statuses = [results[key] for key in keys]
        passed = sum(success for success, _ in statuses)
        critical = sum(required for _, required in statuses)
        critical_passed = sum(success and required for success, required in statuses)
        print(f"{name}: {passed}/{len(keys)} ({100 * passed / len(keys):.2f}%), "
              f"críticos {critical_passed}/{critical}.")


if __name__ == "__main__":
    try:
        result = check(sys.argv[1], sys.argv[2], sys.argv[3])
    except (OSError, ValueError, KeyError, TypeError, IndexError, ET.ParseError) as exc:
        print(f"No se pudo verificar la matriz: {exc}", file=sys.stderr)
        result = 1
    sys.exit(result)
