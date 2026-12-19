# Validación aislada antes de RC

18 de diciembre de 2026. Base inicial `919c9f0` y base final `59ccb5c` en `main`, con árboles idénticos, más los cambios locales de esta validación. Laboratorio desechable con PostgreSQL 17, frontend compilado, cola y worker, Chromium en sesiones independientes y proveedores simulados. Las propiedades, cuentas y fotos de captación fueron sintéticas. La aceptación con cuentas, teléfonos, dispositivos e inventario reales sigue en el [tablero](tablero-antes-rc.md).

## Inventario público

| Prueba | Resultado observado | Evidencia |
| --- | --- | --- |
| I1 · Descubrimiento web | La prueba roja encontró la portada sin enlace y la ficha sin datos en su HTML. Una segunda prueba roja obtuvo 404 del sitemap. Después, Chromium sin JavaScript siguió el enlace a casas en Zapopan y leyó título, municipio, operación y precio. El listado distinguió el municipio y el borrador. Al retirar la ficha, el mismo enlace devolvió 404, el sitemap y el listado la excluyeron, y la pestaña abierta mostró la retirada sin recargar. | [Recorrido Chromium](../../frontend/e2e/public-inventory.spec.ts) · [Publicación](../../backend/tests/test_publication.py) |
| I2 · Consulta interactiva | La inicialización devolvió 404 antes de implementar `/mcp`. Después, un cliente independiente del servidor descubrió las dos herramientas de lectura y comparó sus respuestas con el catálogo. Refinó a tres o más recámaras conservando tipo, municipio, operación y moneda. Identificó las recámaras desconocidas y las excluyó al pedir solo datos confirmados. Al iniciar el frontend compilado con el backend inaccesible, la búsqueda devolvió el error `catalogo_no_disponible`. | [Cliente de prueba](../../frontend/e2e/public-inventory.spec.ts) |
| I3 · Privacidad y vigencia | La prueba roja reprodujo un precio oculto devuelto por la API pública local. Tras corregir la proyección, la ficha mostró «Precio por consultar». HTML, datos serializados, API y MCP ocultaron el importe, la moneda y los datos privados. La consulta anónima conservó la proyección de características y ubicación aproximada sin crear conversaciones, prospectos, seguimientos ni avisos. La paginación, cero coincidencias y el detalle retirado o en borrador se comprobaron por HTTP. | [Pruebas de inventario](../../frontend/e2e/public-inventory.spec.ts) · [Regresión de precio](../../backend/tests/test_publication.py) |

## Carreras y límites

| Prueba | Resultado observado | Evidencia |
| --- | --- | --- |
| A1 · R09-02 | Dos solicitudes se bloquearon a la vez en PostgreSQL y se invirtió el orden de llegada. En cada caso se observó una cita en CRM sin recarga y un evento en Calendar simulado. El segundo prospecto recibió 422 con el motivo, consultó un horario diferente y obtuvo una nueva propuesta. La primera corrida esperó cinco segundos por la segunda propuesta y agotó el plazo. La repetición esperó el cambio observable de horario dentro del plazo de generación del laboratorio. | [Carrera de citas](../../frontend/e2e/prospect-visit.spec.ts) |
| B1 · R08-02, R10-02 y R10-03 | Con el borrador detenido en el proveedor simulado, la baja produjo cero transmisiones. Con la aceptación registrada y la respuesta HTTP detenida, produjo una transmisión previa. Después de reiniciar el worker, repetir el trabajo, ejecutar mantenimiento y enviar una consulta nueva, ambos casos conservaron la baja y cero envíos posteriores. | [Carrera de seguimiento](../../frontend/e2e/followup-race.spec.ts) |
| B3 · R10-01, R10-02 y R10-05 | Mantenimiento repetido un microsegundo antes del inicio, al inicio, un microsegundo antes del cierre y al cierre. Se registraron cero intentos del día antes de abrir, un intento al abrir o antes de cerrar y un intento omitido al cierre. La suite también comprobó pausa, cita, plantilla y credencial caducadas, y una consulta nueva tras la baja. | [Seguimiento y ventanas](../../backend/tests/test_followups.py) · [Recuperación de seguimiento](../../backend/tests/test_followup_recovery_contracts.py) |
| C1 · R05-02 y R13-01 | El propietario aceptó en el navegador y PostgreSQL retuvo a la vez la acción del CRM y la tarea tomada por el worker. En ambos órdenes quedaron una transición y un aviso por canal al repetir el trabajo. CRM y propietario vieron la publicación sin recargar. Correo archivado, WhatsApp simulado y Telegram bloqueado por falta de destino. Al retirar la captación, la URL de la foto pasó de 200 con `no-store` a 404 para el público y conservó 200 para el propietario. | [Carrera de publicación](../../frontend/e2e/owner-capture.spec.ts) |
| D1 · R01 | Las rutas rechazaron enlaces vencidos de verificación, recuperación e invitación. Reemitir la invitación invalidó la anterior y la vigente creó una sola identidad. Con el expediente ya consultado, la sesión del propietario desactivado obtuvo 401 y la cuenta que pasó de administrador a asesor obtuvo 403 al intentar leer y escribir. La sesión que conservó permiso leyó la misma revisión y el mismo historial. | [Contratos HTTP de cuentas y expediente](../../backend/tests/test_owner_http_contracts.py) |
| E2 · R12-02 | Venta y renta por separado desde el endpoint de resultado de la ficha. Dos sesiones compitieron por la confirmación. Cada caso devolvió un 200 y un 409, conservó centavos y correo de la sesión ganadora, retiró la ficha de la operación confirmada y mantuvo pública la otra intención. | [Resultado desde la propiedad](../../backend/tests/test_property_outcomes.py) |
| E3 · R12-03 y R12-05 | Se corrigió y anuló una venta y se revirtió una renta ya concretada. Una lectura nueva de cada historial conservó el precio inicial, los motivos y la fecha de reversión. Cada cambio respetó la revisión y el historial de la otra intención. Una cuenta ajena recibió 403 para ambos historiales. | [Historial de cierres](../../backend/tests/test_closings.py) |

En la primera corrida integral, C1 publicó correctamente con CRM primero. Con el worker primero, el trabajo de correo se hizo visible antes de que terminara la transacción que creó el aviso. El consumidor obtuvo `CaptureDelivery.DoesNotExist` y el correo quedó pendiente. La prueba de regresión reprodujo el problema con una segunda conexión que vio el trabajo antes del commit. El despacho usa ahora la conexión de Django también en procesos del worker. La regresión comprobó que un rollback elimina el trabajo y que otro proceso solo lo ve tras el commit. [Despacho transaccional](../../backend/worker/dispatch.py) · [Regresión](../../backend/tests/test_operational_work.py)

Se repitió el corte real del worker de captación con SMTP simulado. El ensayo recuperó un trabajo y dejó dos envíos ambiguos para revisión en **91.36 s** desde la disponibilidad. El proveedor no registró transmisiones duplicadas. F2 conserva abiertas las variantes de caída en citas, conversación y seguimiento. [Ensayo de recuperación](../../backend/scripts/check_worker_recovery.py)

## Contratos y sensibilidad

F3. El OpenAPI exportado coincidió con las 42 rutas del archivo del frontend y los tipos regenerados coincidieron byte a byte. La prueba del proxy creó y leyó una conversación con la sesión y su CSRF. La colección del navegador atravesó también rutas Django de cuentas, borradores, avisos y exclusividad fuera del esquema.

Cada mutación se aplicó sola en una copia desechable. Las tres pruebas pasaron en la copia base. Al restaurar cada archivo, la siguiente mutación partió de su contenido original.

| Cambio en la copia | Prueba que falló | Fallo observado |
| --- | --- | --- |
| Dejar fichas sin publicar en el inventario del sitemap | [Publicación y sitemap](../../backend/tests/test_publication.py) | La URL de la ficha siguió en el XML tras despublicarla. |
| Omitir el retiro del precio local oculto | [Importe oculto](../../backend/tests/test_publication.py) | El detalle devolvió `1500000.00` en lugar de un importe nulo. |
| Devolver 400 en vez de 405 desde el control de método de la cuenta | [Contrato HTTP de propietario](../../backend/tests/test_owner_http_contracts.py) | Un PATCH no admitido devolvió 400. Cambiar el código en el handler interno por sí solo conservó el 405, porque el control anterior atendió la solicitud. |

## Repetición

`bash scripts/test-capture-browser.sh` arranca y elimina su propio entorno. Acepta un archivo `.spec.ts` o un filtro `-g`. Para la suite de backend se usó `backend/scripts/run_scenario_suite.py` contra otro PostgreSQL temporal, con carga de variables desde archivos desactivada. Los proveedores externos se probaron con dobles. El token real de Meta no intervino.

Tras arreglar el encolado, la primera colección completa aprobó 15 de 17 casos. Una propiedad publicada en un recorrido anterior movió la casa de I1 a la página siguiente y apareció en I2 con recámaras desconocidas. Se corrigieron las pruebas para seguir la paginación en I1 y usar un presupuesto propio de sus datos sintéticos en I2.

La repetición aprobó los **17 casos de Chromium** de seis archivos. El backend aprobó **958 pruebas** y omitió dos consultas opcionales a Haiku real. Aprobó **109/109** escenarios de integración simulados, incluidos **107/107** críticos. Cobertura de **95.80 %** de líneas y **90.72 %** de ramas. El frontend aprobó **107 pruebas**, comprobó los tipos y compiló para producción. Django no detectó migraciones nuevas.

F1 conserva abierto el vínculo de cada obligación de R01 a R15 con sus variantes y resultados. [Catálogo de obligaciones](../design/tdd-general-recorridos.md#evidencia-reutilizable-para-los-primeros-recorridos)

## Continuación del laboratorio

18 de diciembre de 2026. Base `59ccb5c` más cambios locales, con PostgreSQL 17, worker, Chromium y datos sintéticos. Los entornos se crearon para las pruebas y las integraciones se simularon.

La suite de backend aprobó **1 072 pruebas** y omitió dos consultas opcionales al modelo real. Pasaron **109/109** escenarios modelados y **107/107** críticos. La cobertura fue **95,91 %** de líneas y **90,92 %** de ramas. Pasaron las **107 pruebas frontend**, la compilación para producción, los tipos y la creación y lectura de una conversación a través del proxy real. Django no detectó migraciones nuevas. La tabla de F1 enlaza 73 de 88 obligaciones con al menos una evidencia. [Trazabilidad](../design/tdd-general-recorridos.md#evidencia-reutilizable-para-los-primeros-recorridos)

Chromium aprobó **22 casos en dos corridas**. En la colección completa pasaron 19. Los tres recorridos de borrador recibieron HTTP 429 de inicio de sesión por compartir la IP del proxy con los casos previos. Pasaron al repetirlos con la ventana de inicio de sesión renovada solo para esa IP en la base del laboratorio. La aplicación conserva su límite de inicio de sesión.

| Prueba | Resultado observado | Evidencia |
| --- | --- | --- |
| A2 | La agenda mostró la edición externa y conservó los dos horarios hasta aceptarla. Al perder las respuestas a PATCH y DELETE, la cita conservó una o ambas ocupaciones según su estado. El mantenimiento verificó y liberó cada horario. La bitácora del proveedor registró un evento, un PATCH y un DELETE. Chromium completó el recorrido en 4,2 min. | [Visitas](../../frontend/e2e/prospect-visit.spec.ts) |
| A3 | El cambio de responsable de la ficha dejó la cita y su conexión bajo el asesor original. Cambiar la identidad OAuth durante una visita obtuvo 409. El refresh rechazado dejó la cita en revisión. Las dos proyecciones HTTP conservaron las 17:30–18:30 de Guadalajara aunque en UTC cambió la fecha. | [Autorización y cita](../../backend/tests/test_calendar_authorization_contracts.py) |
| B2 | Dos contextos verificaron el mismo número después del límite de reenvío, conservaron historias privadas y comprobaron que la autorización comercial no se heredaba. La primera sesión concedió y retiró el permiso desde el formulario. La prueba roja encontró dos pendientes para el mismo prospecto tras reasignarlo. Después de agruparlos, el asesor vigente y el administrador vieron un pendiente y el asesor anterior vio cero. | [Chromium](../../frontend/e2e/prospect-visit.spec.ts) · [Regresión HTTP](../../backend/tests/test_prospects.py) |
| B4 | Pasaron las 100 situaciones de varios turnos. Se registraron hechos, acciones permitidas y resultados por perfil y familia. | [Corpus determinista](corpus-q9-2026-12-18.md) |
| C2 | Falló la preparación del segundo aviso y la transacción revirtió la aceptación y los trabajos. El acuerdo anterior siguió terminado y su PDF accesible al dueño. Dos sesiones aceptaron el vigente y obtuvieron la misma decisión, con un acuerdo y un aviso por cada canal. Una revisión y una versión obsoletas recibieron rechazo. | [Renovación](../../backend/tests/test_operational_work.py) |
| C3 | La prueba roja encontró `123000.00` en una tarjeta de la conversación después de ocultar el precio. La proyección vuelve a consultar las fichas al leer el historial. Las variantes de retirada y vencimiento eliminaron la oferta de las lecturas activas y los filtros, conservaron el interés histórico y exigieron autorización para republicar. El precio siguió oculto. Los casos nuevos usan HTTP y comparten la comprobación de ficha abierta en Chromium de I1. | [Vigencia de la conversación](../../backend/tests/test_capture.py) |
| C4 | El destinatario de Telegram fue el asesor asignado al momento del envío. El enlace solo abrió con autorización. Correo aceptado, WhatsApp leído tras callbacks firmados simulados y Telegram fallido conservaron estados independientes. El callback de fallo tardío no degradó WhatsApp y el CRM ofreció reintento para Telegram. | [Destinatario y callbacks](../../backend/tests/test_notification_architecture.py) |
| C5 | Chromium retuvo una corrección local al recibir la lectura tardía, ocultar la pestaña y perder la conexión. Mostró el conteo como no disponible durante el corte. Al volver conservó el filtro y contó los pendientes vigentes al crear uno y resolver otro. Al invalidar la sesión mostró el acceso al equipo y la lectura directa devolvió 403. | [Reconexión y sesión](../../frontend/e2e/owner-capture.spec.ts) |
| D2 | El formulario desactivó el reenvío hasta los 60 s y desactivó la confirmación a los cinco minutos exactos según su reloj. El servidor comprobó ambos límites un microsegundo antes y en el instante exacto. El cambio de número rechazó el código en la otra sesión y la nueva contraseña invalidó el acceso de la sesión anterior. Al volver a entrar se conservaron el número nuevo y el borrador. | [Cuenta en Chromium](../../frontend/e2e/owner-account.spec.ts) · [Límites del servidor](../../backend/tests/test_phone_simulation.py) |
| D3 | Chromium reabrió un borrador rural con referencia y punto, cargó un PDF y perdió la segunda foto mientras otra sesión confirmó un precio nuevo. La prueba roja obtuvo 250 000 al guardar, aunque la otra sesión ya había confirmado 275 000. Al reutilizar la reconciliación de borradores, guardar conservó el precio concurrente y la descripción local. Se conservaron los bytes del PDF, la identidad y los bytes de la primera foto y quedó exactamente una segunda foto tras reintentar. La ubicación se sembró con coordenadas sintéticas. | [Carga y edición concurrente](../../frontend/e2e/owner-draft.spec.ts) |
| D4 | Se comprobó el límite de 250 MB con metadatos de tamaño sintéticos y el de duración con FFmpeg a 119, 120 y 121 s. FFmpeg transcodificó MP4, MOV y WebM. Cancelar la sustitución conservó la versión anterior. Al despublicar se rechazó una URL pública nueva. La URL ya emitida conservó acceso 299 s y expiró a los 300 s en el doble de S3. | [Transcodificación, cancelación y caducidad](../../backend/tests/test_capture_video.py) · [Tamaño](../../backend/tests/test_media_safety_contracts.py) |
| F5 | Se guardaron bitácora y huella fuera de la base y se restauraron con `pg_dump` y `pg_restore` en otra base. El control de arranque del ensayo bloqueó un PDF ausente, un PDF corrupto, una clave ausente y una segunda conexión procesadora. Con la copia íntegra, el propietario volvió a leer el expediente y descargar el mismo PDF. La cuenta ajena recibió 404. Este control se ejecutó en el laboratorio. F6 sigue pendiente en infraestructura de RC. | [Ensayo reproducible](../../backend/scripts/check_restore_preflight.py) |
| G1 | Dos cuentas sintéticas devolvieron el mismo ID externo. El barrido repitió el ID, perdió el lease y reanudó la página pendiente después de cambiar la fuente principal. Se rechazó al worker anterior. Tras dos reimportaciones quedaron dos orígenes, una sola ficha y ninguna revisión duplicada. La fuente vigente mantuvo precio y dirección privados y respetó la exclusión manual. Pasaron 47 contratos de importación y continuidad. | [Barrido y procedencia](../../backend/tests/test_easybroker.py) · [Continuidad](../../backend/tests/test_sync_resume_contracts.py) |

### F4. Lecturas HTTP bajo carga

PostgreSQL 17, Django `runserver` y un cliente por sesión en la VM de Docker de 10 vCPU y 33,7 GB. Se usaron 1 000 propiedades y 10 000 mensajes sintéticos, con 10 mensajes en cada conversación leída. Cada perfil intentó 1 000 lecturas medidas por ruta tras tres rondas de calentamiento por sesión. Los percentiles corresponden a las respuestas exitosas. [Perfil HTTP reproducible](../../frontend/e2e/http_profile.py)

| Sesiones | Ruta | Lecturas exitosas | p99 | Peor observación | HTTP 503 medidos / calentamiento |
| --- | --- | ---: | ---: | ---: | ---: |
| 10 | Catálogo | 1 000 | 78,28 ms | 95,34 ms | 0 / 0 |
| 10 | Conversación | 1 000 | 108,32 ms | 119,83 ms | 0 / 0 |
| 100 | Catálogo | 991 | 691,90 ms | 1 069,56 ms | 9 / 3 |
| 100 | Conversación | 991 | 1 345,22 ms | 1 603,57 ms | 9 / 2 |

Las lecturas dejaron cero mensajes nuevos y cero trabajos de conversación. En otra base aislada se envió un mensaje y se repitió su identificador por sesión, con dos ranuras del worker y el modelo simulado. Una prueba previa de escritura expuso un error del doble al pedirle una respuesta libre. A los 90,24 s del perfil de estrés quedaron 41 trabajos y 52 respuestas con error. La repetición usó una consulta con respuesta prevista en el doble. Los turnos admitidos por el servidor terminaron sin errores del modelo en ambas concurrencias.

| Sesiones | HTTP 200 | HTTP 503 | p99 HTTP | Peor HTTP | Pico de trabajos | Respuestas finales | Duplicados | Vaciado de cola |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 20 | 0 | 177,61 ms | 177,61 ms | 10 | 10 | 0 | 6,18 s |
| 100 | 186 | 14 | 1 880,76 ms | 1 895,82 ms | 93 | 93 | 0 | 15,11 s |

F4 sigue abierto para medir reacción visible al clic y propagación entre sesiones en navegador. Los tiempos de cola de esta corrida corresponden al proveedor simulado.

### F2. Corte físico del worker

Se detuvo el proceso con SIGKILL después de que tomó la tarea. La medición empezó al restablecer base, cola, worker y proveedor simulado. [Reproducción aislada](../../scripts/test-worker-interruption.sh)

| Tarea | Estado al cortar | Resultado |
| --- | --- | --- |
| Conversación | Generación iniciada, trabajo `doing` y respuesta del modelo detenida | A los 183 s la revisión 1 seguía sin respuesta, la ejecución seguía `running` y el trabajo, `doing`. Incumplió los tres minutos. |
| Cita | La operación estaba `running` y Calendar simulado aún no había respondido | A los 184 s la cita seguía `pending`, su operación seguía `running` y el proveedor registraba cero eventos. Incumplió los tres minutos. |
| Seguimiento | El proveedor simulado ya había aceptado el envío y el worker seguía esperando el recibo | A los 153 s y 158 s, en dos ejecuciones, el intento y la entrega estaban en estado incierto. La bitácora del proveedor conservó una sola transmisión aceptada por ejecución. |

### Accesibilidad de escritorio

En Chromium, Enter abrió Captación, las flechas e Inicio/Fin movieron el foco y la selección por los estados, y Tab enfocó una tarjeta pendiente. Enter abrió la tarjeta y mostró «Solo aprobar». La casilla de dispositivos sigue abierta para Safari en iPhone, Chrome en Android y los recorridos físicos de cámara, archivos, orientación y retorno a sesión.
