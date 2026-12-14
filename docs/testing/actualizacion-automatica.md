# Actualización automática sin F5

13 de diciembre de 2026. Guillermo reportó que la aceptación de exclusividad no se reflejaba en Inventario hasta recargar. Los indicadores se consultaban periódicamente, pero el inventario y el expediente conservaban la lectura inicial.

## Comportamiento

Consultas automáticas cada dos segundos en pantallas visibles del CRM, Propietarios y catálogo público. La ficha pública también vuelve a comprobar vigencia. Las consultas conservan filtros, selección y páginas cargadas. Una edición de datos de captación o prospecto pausa la sustitución del detalle; los borradores del propietario no se reemplazan. Al recuperar foco, conexión o visibilidad se consulta inmediatamente. No se reintentan escrituras ni se ejecutan aceptaciones o publicaciones por actualizar la pantalla.

La interfaz distingue actualización activa, pausa y reconexión. Una lectura fallida conserva los últimos datos y reduce la frecuencia con espera progresiva de hasta treinta segundos. No simula un conteo cero.

Es actualización por consultas periódicas, no push mediante WebSocket/SSE. En condiciones normales el cambio aparece en unos dos segundos más la latencia de red. No hay garantía de inmediatez cuando la conexión falla o el navegador está suspendido.

## Validación

- 102 pruebas frontend aprobadas; tipos y compilación Docker correctos.
- Pruebas del hook real: otro cliente cambia el estado sin remontar, solicitudes sin solapamiento durante avisos repetidos, reconexión, conservación del último resultado, pausa de pestaña oculta y edición, y limpieza al desmontar.
- Pruebas de sesiones: aceptación actualiza lista y expediente; selección o cuenta distintas descartan respuestas antiguas; el propietario no pierde borradores ni acciones confirmadas por una lectura anterior.
- Prueba en Chrome, `http://localhost:3000/crm`: tras cargar la versión nueva, una ficha privada temporal apareció al crearla desde otro proceso y desapareció al retirarla, sin navegar ni recargar entre los cambios. El inventario volvió a una sola propiedad. No se cambió, publicó ni aceptó «Casa con patio».
- Se actualizó únicamente el contenedor web con los mismos manifiestos del entorno. No se cambiaron esquema, migraciones, credenciales ni reglas de publicación.
