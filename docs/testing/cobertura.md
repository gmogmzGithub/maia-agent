# Cobertura automatizada del backend

CI exige dos mínimos independientes: **93% de líneas** y **90% de ramas**.
La comparación usa los conteos exactos; el redondeo del porcentaje mostrado no permite aprobar por debajo del mínimo.

Validación local del 13 de diciembre de 2026, en una ejecución limpia:

| Métrica | Resultado | Mínimo |
| --- | --- | --- |
| Líneas | 95.78% (8325/8692) | 93% |
| Ramas | 90.73% (2446/2696) | 90% |
| Suite backend | 943 aprobadas, 2 omitidas | Sin fallos |

La [matriz de aceptación externa simulada](aceptacion-externa.md) también exige
99% de sus escenarios y 100% de sus críticos, sin acreditar recepción física.

Desde `backend`:

```sh
uv sync --frozen
uv run python scripts/run_scenario_suite.py
uv run coverage json
uv run python scripts/check_coverage.py
```

`coverage run` reemplaza los datos anteriores. No usar `--append` para la aceptación final.
Para investigar pendientes: `uv run coverage report -m` o `uv run coverage html`.

Se mide todo el código de `agent`, `api`, `datalayer`, `harness`, `llm_ops`,
`worker` y `maia`, incluidos los módulos no importados durante las pruebas.
Solo se excluyen las migraciones históricas. Los tests y las herramientas de
desarrollo no forman parte del denominador de aplicación.

Las pruebas ejercitan contratos HTTP, reglas de acceso, estados de captación,
publicación, agenda, sincronización, entregas y recuperación ante errores.
Los proveedores externos usan transportes simulados: superar la cobertura no
demuestra recepción real de WhatsApp o email, ni sustituye la aceptación con
cuentas reales de EasyBroker. El frontend no está incluido en esta medición;
estos umbrales corresponden exclusivamente al backend.

Las nuevas regresiones también protegen dos correcciones de entrega: rechazar
recibos de WhatsApp demasiado largos antes de guardarlos y reutilizar un cliente
HTTP suministrado a Resend sin abrirlo ni cerrarlo por segunda vez.
