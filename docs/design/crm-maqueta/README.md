# Maqueta del CRM de Maia

Artefacto de diseño independiente con datos ficticios. No se conecta a las API de Maia, Google ni EasyBroker; las acciones solo alteran los ejemplos en memoria. Restablecer ejemplo recupera los datos iniciales.

## Abrir

Desde la raíz del repositorio:

~~~sh
python3 -m http.server 8766 --bind 127.0.0.1 --directory docs/design/crm-maqueta
~~~

Abrir [la maqueta](http://127.0.0.1:8766).

## Recorridos de revisión

- Inventario: búsqueda, filtros, badge de listas para publicar y detalle de ficha. Publicar solicita confirmación y actualiza únicamente los ejemplos.
- Solicitudes: bandeja por estado, expediente con secciones de datos/revisión/exclusividad/historial y enlaces con la ficha de inventario. Una solicitud recién recibida no tiene ficha vinculada.
- Citas: Mes, Semana y Día, cambio de fecha, Hoy, filtros por asesor/estado, detalle, citas superpuestas y +N más. Crear y reprogramar ilustran una solicitud pendiente; no representan una comprobación real de disponibilidad.
- Móvil: menú compacto, tarjetas de inventario y detalle completo de solicitud. Primera vista del calendario Día; después recuerda la vista elegida en este navegador.
- Prospectos, Asesores y EasyBroker: ejemplos de navegación e indicadores comunes. Sus recorridos internos no están desarrollados en esta maqueta.

Las ilustraciones, personas, inmuebles, precios y citas son ejemplos. El calendario usa diciembre de 2026 y el botón Hoy vuelve al día 13 de ese mes.

## Verificación

JavaScript comprobado con node --check. Se ejecutaron 24 comprobaciones del DOM para navegación, filtros, relación entre expediente/ficha, vistas Mes/Semana/Día y coherencia de indicadores al simular una publicación. Se inspeccionó en navegador la presentación de escritorio y a 390 px, incluido el detalle móvil sin desbordamiento horizontal.

El [diseño y sus acuerdos](../crm-navegacion-y-agenda.md) requieren confirmación final tras revisar esta maqueta. Las simulaciones no acreditan aceptación del CRM real ni de sus integraciones.
