# Navegación y agenda del CRM

13 de diciembre de 2026. Integración local del [diseño acordado](../design/crm-navegacion-y-agenda.md), autorizada por Guillermo al pedir implementar y mostrar el diseño nuevo en `/crm`.

## Validación

- Backend: 384 pruebas aprobadas, 2 omitidas. Incluye autorización staff, vigencia y sesión de Google, requisitos reales de publicación, deduplicación de solicitudes y separación entre fichas y conexiones con fallos.
- Frontend: 83 pruebas aprobadas. Incluye fechas de Guadalajara, semanas desde lunes, navegación entre meses, citas simultáneas y nocturnas, y el calendario React real al abrir un día y seleccionar una cita.
- Tipos, Ruff, contrato OpenAPI y comprobación de migraciones correctos, sin nuevas migraciones para este cambio.
- Proxy real: creación y lectura de conversación a través del website, correctas.
- Compilación y arranque local mediante los manifiestos existentes de correo, Google y POC.

## Comprobación manual de lectura

En Chrome, sobre datos existentes: navegación con indicadores reales, Inventario con publicación/origen/estado comercial separados, Mes/Semana/Día, cambio de fecha, detalle de cita y apertura de «Residencia de Campo» en Solicitudes de captación, Por atender. Al cambiar de sección se conservó la selección. A 390 px, solicitudes y calendario sin desbordamiento horizontal de la página. Se restauró el tamaño del navegador.

No se aprobaron captaciones, aceptaron acuerdos, publicaron inmuebles ni crearon, reprogramaron o cancelaron citas durante esta comprobación. Esas escrituras conservan sus pruebas automáticas y requieren aceptación manual del recorrido completo. La verificación real del celular por WhatsApp continúa pendiente; el POC usa evidencia simulada identificada.

## Retomar aceptación

Continuar desde «Residencia de Campo»: revisar como equipo, confirmar los datos con Guillermo, y después comprobar exclusividad y publicación con las cuentas correspondientes. La validación visual no acredita aceptación de la integración real con Google ni entrega real de WhatsApp.
