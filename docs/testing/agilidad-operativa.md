# Agilidad operativa y accesos individuales

Implementación del diseño aprobado Q1–Q12 en `docs/design/agilidad-y-pendientes-operativos.md`.

## Comportamiento

- `/crm` abre Pendientes. La bandeja se actualiza con la consulta automática existente, normalmente cada dos segundos mientras la página está visible. No usa WebSockets.
- Cada acción conserva una identidad por expediente y acción. Muestra responsable, antigüedad disponible y acceso al registro. Leer un aviso o abrir un registro no resuelve la acción.
- Orden: bloqueos humanos, citas de las próximas 24 horas y acciones listas para avanzar; después fecha dentro de cada grupo. Los registros que no conservan el inicio de una incidencia muestran antigüedad no disponible.
- Incluye captaciones recibidas, solicitudes del propietario, publicación manual o detenida, exclusividades vencidas, atención humana, revisión/resultado de citas, borradores de cierre e incidencias de avisos, asignación, EasyBroker y mensajes WhatsApp por revisar.
- Captación incluye exclusividades aceptadas en Por atender y ofrece acceso destacado al siguiente paso. Un único indicador de conexión ocupa la cabecera del CRM.

## Publicación

La acción principal es «Aprobar y autorizar publicación»; «Solo aprobar» conserva publicación manual. Los clientes HTTP anteriores, que no envían `authorize_publication: true`, mantienen el comportamiento manual. La migración no autoriza expedientes anteriores.

La autorización conserva datos comerciales y fecha de revisión. La aceptación expresa del propietario registra un trabajo durable. El trabajo vuelve a comprobar aprobación, acuerdo vigente, requisitos, ausencia de solicitud del propietario, retirada y cierre bajo bloqueo. Publica mediante la misma operación que la publicación manual. Avisos y cambios se confirman juntos en la base de datos.

Los cambios comerciales, retirada o rechazo eliminan la autorización. La renovación exige otra aceptación y autorización expresa. Los bloqueos comerciales muestran su motivo. Los fallos técnicos admiten hasta cuatro intentos; después quedan visibles para resolución manual. Despublicar manualmente cancela una autorización anterior: un trabajo atrasado no vuelve a publicar.

«Casa con patio» conserva publicación manual. Ninguna prueba de este cambio acepta su contrato ni publica ese inmueble.

## Permisos y cuentas

- La migración `0024_operational_access` conserva a los usuarios staff existentes como administradores. No cambia tablas ni identificadores existentes.
- El asesor individual se vincula a un usuario mediante invitación del administrador. Un enlace vence en 24 horas y se consume una sola vez. Reemitirlo invalida el anterior y su correo pendiente.
- Una cuenta existente utiliza su contraseña actual; conserva sus datos de propietario. Una cuenta nueva define contraseña. La invitación no degrada administradores existentes ni permite elegir un rol desde el registro público.
- La bandeja, captaciones, prospectos y conversaciones se limitan por responsable. En conversaciones con prospecto manda la asignación actual del prospecto.
- El inventario comercial es compartido. Las filas ajenas omiten datos privados, notas, fuente privada y enlaces a expedientes/cierres. Los archivos privados, contratos y puntos exactos conservan autorización separada.
- Ambos responsables de una cita pueden coordinarla; eso no abre la conversación privada del otro asesor. El responsable del inmueble puede seleccionar participantes de sus citas para registrar un cierre, mediante una proyección mínima de identidad y contacto.
- El administrador gestiona equipo, integraciones y reasignaciones. Reasignar una captación mueve el acceso privado sin exigir otra aprobación comercial.
- El límite HTTP deniega capacidades CRM desconocidas a asesores. Las consultas de listas aplican sus propios filtros; las escrituras de captación, publicación y cierre vuelven a comprobar el expediente.

## Avisos

Los nuevos avisos Telegram explican el siguiente paso y enlazan al expediente. Se guardan proveedor, identificador de mensaje e intentos. `sent` acredita aceptación de Telegram, no notificación del dispositivo ni lectura. Los avisos antiguos no reciben identificadores inventados ni se reenvían automáticamente.

WhatsApp al propietario sigue el modo POC existente: simulado cuando corresponde. La entrega real depende de configuración y plantillas autorizadas. Los recordatorios periódicos siguen pendientes de horarios y plazos. El acompañamiento posterior a la intención continúa pendiente de definición con Santiago.

## Verificación

- Suite completa del backend: 428 pruebas pasaron, 2 omitidas, antes del último caso de reasignación. El archivo `tests/test_operational_work.py` añade aceptación/publicación, bloqueo por condiciones, idempotencia, límites de acceso, colaboración, invitaciones, trazabilidad Telegram y reasignación.
- Frontend: tipos, suite existente y dos pruebas nuevas de bandeja. Se actualizó la clasificación esperada de aceptadas a Por atender.
- Compilación de las imágenes de backend, worker y frontend.
- Comprobación de migraciones: solo la migración nueva prevista.

La entrega real de Telegram/WhatsApp y el alta de asesores por email necesitan aceptación con las personas y proveedores reales. Las pruebas automáticas usan destinatarios ficticios y transporte simulado.

### Comprobación local del 13 de diciembre

- La suite completa pasó con 428 pruebas y 2 omitidas. Después se añadió el caso de reasignación y pasaron los 19 casos de `test_operational_work.py`.
- Migración aplicada al entorno local; backend saludable, worker y website activos. Solo trabajos succeeded al consultar la cola.
- Navegador autenticado: Pendientes muestra una acción de publicación para «Casa con patio», con Guillermo Gomez como responsable y antigüedad visible. El enlace abre la captación en Por atender 1 y el botón Publicar inmueble aparece destacado.
- Estado comprobado en base de datos: accepted, published=false y sin autorización previa. Se preservó la decisión manual del expediente existente.
- Proxy real: creación y lectura de conversación mediante website correctas.
- Respaldo previo a migración fuera del repositorio: `/Users/el-men/.local/share/maia/backups/operational-20261213-180421/database.dump`.
