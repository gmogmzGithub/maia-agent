# Notificaciones de Maia en el CRM y en iPhone

Propuesta para revisión. Incluye avisos operativos para prospectos, propietarios y equipo, y el envío individual desde un expediente del CRM. La beta actual de iPhone abre Maia en una vista web. Recibir avisos con la app cerrada requiere añadir push nativo.

## Punto de partida

- **Captación.** Maia avisa al propietario de cada cambio real de su inmueble. Conserva el historial en Propietarios y prepara correo y WhatsApp según las reglas vigentes. El equipo recibe sus propios Telegram según el cambio y su responsabilidad. La entrega real de WhatsApp al propietario sigue pendiente de aceptación externa.
- **Visitas.** El website muestra el resultado de una cita originada allí. El flujo WhatsApp comunica el resultado en su conversación cuando corresponde. Maia avisa al asesor de la cita y al del prospecto cuando son distintos. El acceso al detalle de una visita se limita a sus permisos.
- **CRM.** Pendientes deriva el trabajo del estado actual del expediente. El expediente ya muestra intentos de entrega. La consulta y las actualizaciones visibles ocurren mientras la interfaz está abierta.

[Arquitectura de notificaciones](../architecture/code-structure.md#notificaciones-por-audiencia-y-entrega-compartida) · [Avisos al propietario](avisos-propietario-exclusividad.md) · [Citas](tercer-incremento-citas.md#crm-y-notificaciones)

## Catálogo inicial

Los pushes de la tabla son propuestas. Se disparan cuando se confirma el cambio de negocio y se exige un dispositivo autorizado para la audiencia.

| Hecho | Destinatario | Push inicial | Al abrir |
| --- | --- | --- | --- |
| Cita confirmada, reprogramada o cancelada | Prospecto de la cita | Sí. Un aviso por cambio confirmado. | Detalle de la cita. |
| Corrección solicitada o exclusividad lista para revisar | Propietario o representante autorizado | Sí. Un aviso por solicitud o versión vigente. | Corrección o acuerdo en Propietarios. |
| Publicación, retirada o cierre confirmado | Propietario o representante autorizado | Sí. También queda en el historial del inmueble. | Estado actualizado del expediente. |
| Recepción de solicitud, cambio de asesor, interés, actividad de visita y otros cambios del inmueble | Propietario o representante autorizado | Historial y canales actuales. | Actualización del inmueble. |
| Prospecto solicita atención o escribe durante la atención humana | Asesor responsable del prospecto | Sí. Un aviso por solicitud de atención abierta, agrupando mensajes posteriores. | Conversación del CRM. |
| Captación lista para revisar o petición nueva del propietario | Asesor responsable. Si la tarea carece de responsable, administrador encargado de asignarla. | Sí, mientras exista la tarea. | Solicitud de captación o asignación. |
| Cita confirmada, reprogramada o cancelada | Asesor de la cita y asesor del prospecto cuando corresponda | Sí, una vez por destinatario. | Vista autorizada de la cita. |
| Cita en conflicto, envío importante bloqueado o trabajo sin responsable | Asesor que puede actuar o administrador responsable de resolver la incidencia | Sí para una cita que requiere intervención. Las incidencias de entrega y asignación aparecen en Pendientes. | Cita, incidencia o asignación. |
| Publicación automática exitosa, importación normal y demás actividad informativa del equipo | Equipo con acceso al expediente | Bandeja del CRM. | Historial del expediente. |

**Siguiente ronda.** Un recordatorio de visita vigente, alertas de búsquedas guardadas o cambios de precio, y un resumen de trabajo para el equipo. Cada suscripción comercial tendría un alta y una baja independientes. La mensajería de autenticación y el seguimiento comercial de WhatsApp conservan sus reglas. [Seguimiento de prospectos](cuarto-incremento-seguimiento.md) · [Reglas de Apple para push](https://developer.apple.com/app-store/review/guidelines/)

## Interfaz

- **CRM.** La campana abre **Notificaciones** con los filtros **Sin leer** y **Todas**. Cada fila muestra qué ocurrió, cuándo y **Ver expediente**. En escritorio se abre un panel lateral. En iPhone se abre una pantalla completa. Leer un aviso actualiza la campana. Resolver el caso actualiza **Pendientes**. Los contadores de trabajo de cada sección mantienen su significado.
- **Propietarios.** La ficha muestra la última actualización y su historial. Si existe una acción, aparece antes del historial con el acceso directo a corregir o revisar el acuerdo. El push lleva a esa acción después de verificar la sesión.
- **Prospecto.** El aviso abre su cita o conversación. La opción **Avisarme en este iPhone** aparece tras una acción útil, como agendar una visita. La app conserva la consulta normal aunque el permiso de iOS esté desactivado.
- **Preferencias.** La persona puede desactivar push desde Maia o iOS. Para el equipo puede elegir qué alertas operativas llegan al iPhone y cuáles consulta en el CRM. La primera versión mantiene correo, WhatsApp y Telegram según las reglas actuales. Las actividades informativas del equipo se consultan en la bandeja.

| Audiencia | Texto en el iPhone | Destino |
| --- | --- | --- |
| Prospecto | **Tu visita cambió de horario.** Abre Maia para ver los detalles. | Cita. |
| Propietario | **Tu acuerdo está listo para revisar.** | Acuerdo vigente. |
| Equipo | **Un prospecto pidió atención.** | Conversación autorizada. |

El aviso visible en pantalla bloqueada usa texto breve. El nombre del prospecto, el teléfono, las direcciones privadas, los precios de cierre y los documentos se muestran dentro del expediente autorizado. En primer plano, la bandeja se actualiza sin repetir el mismo aviso como banner si la persona ya está viendo ese expediente. [Guía de Apple sobre notificaciones](https://developer.apple.com/design/human-interface-guidelines/notifications/)

## Envío individual desde el CRM

**Notificar** aparece en el expediente cuando el usuario del CRM puede comunicarse con su destinatario. Ofrece **Recordar visita confirmada** al prospecto, **Solicitar información** al propietario y **Avisar al responsable** dentro del equipo. La opción interna abre el expediente para el responsable que ya tiene acceso. La confirmación muestra quién recibirá el aviso, el canal elegible y el texto exacto. Se registra quién lo ordenó y cuándo. Si Maia ya programó el mismo recordatorio o el expediente cambió mientras se mostraba la vista previa, el CRM muestra ese estado y actualiza la acción disponible.

La cancelación de una cita y la aprobación de una captación siguen pasando por sus acciones habituales. Los cambios confirmados generan sus propios avisos. El expediente presenta los estados por canal, incluido **Aceptado por el proveedor**, **Entregado** cuando existe recibo, **Omitido** e **Incierto**. El reintento aparece cuando la entrega sigue vigente y su estado lo permite.

## Diseño técnico

1. **Evento y destinatario.** Reutilizar la política de audiencia de `datalayer/notifications.py` y los eventos confirmados actuales. Registrar un aviso por evento y destinatario, con entregas independientes por canal. La bandeja lee proyecciones autorizadas. Los avisos existentes conservan su identidad y su historial.
2. **Bandeja y lectura.** Guardar la lectura por destinatario. La fuente de Pendientes sigue siendo el estado de negocio. Consultar, recibir o abrir una notificación no modifica una cita ni acepta un contrato.
3. **Push de iPhone.** Registrar el dispositivo en APNs y vincularlo en el backend a la sesión autenticada. Un prospecto con sesión de chat solo puede vincular avisos de su propio chat o cita cuando esa sesión todavía acredita el acceso. Renovar la vinculación cuando cambie el token y revocarla al cerrar sesión, cambiar de cuenta o perder acceso. Separar las instalaciones y credenciales del sandbox de las de producción. Pedir permiso en contexto y después de explicar qué avisos recibirá. [Registro en APNs](https://developer.apple.com/documentation/usernotifications/registering-your-app-with-apns) · [Permiso en iOS](https://developer.apple.com/documentation/usernotifications/asking-permission-to-use-notifications)
4. **Entrega y enlaces.** Usar la cola y las reglas de intento existentes. Revalidar vigencia y destinatario antes de transmitir. El push lleva un identificador de aviso y texto mínimo. Al tocarlo, la app abre el expediente después de revalidar permisos. Si cambió el responsable o caducó la acción, abrir únicamente lo que el permiso actual permite y mostrar el estado vigente. La aceptación de APNs confirma que recibió el envío, y la apertura se registra cuando la app carga el aviso.
5. **Recuperación.** La clave por evento, destinatario y canal evita envíos duplicados al repetir una escritura. Una entrega incierta conserva su estado y pasa a revisión cuando corresponde. Los cambios antiguos se consultan en el historial. Las pruebas de sandbox usan dispositivos y destinatarios autorizados.

## Primera entrega propuesta

La primera entrega incluye **cambios de cita**, **solicitud explícita de atención humana** y **acuerdo listo para revisar**. Cubren los tres destinatarios y permiten validar los enlaces a cita, conversación y expediente. La segunda incorpora el resto del catálogo operativo y los envíos individuales desde el CRM. Probar primero en sandbox con dos prospectos, dos propietarios y dos asesores, más un administrador.

| Prueba | Resultado esperado |
| --- | --- |
| Dos workers procesan la misma confirmación. | Un aviso por persona y canal. Un asesor que cumple dos roles recibe uno. |
| La cita cambia dos veces y el primer push sigue en cola. | Sale el aviso vigente. El historial conserva ambos cambios reales. |
| El responsable cambia entre preparar y abrir un aviso. | El nuevo responsable recibe el trabajo vigente. El asesor anterior solo conserva el acceso que ya le da su rol, como el de participante de una cita. |
| El usuario ignora o deniega push, cierra sesión o usa un dispositivo compartido. | Sigue consultando el estado en Maia. El dispositivo desvinculado deja de recibir sus avisos. |
| El destinatario lee el aviso, pero queda una acción. | Baja su contador de lectura. El pendiente operativo sigue visible. |
| El proveedor acepta el push, pero el usuario nunca lo abre. | El historial muestra la aceptación y conserva la lectura pendiente. |
