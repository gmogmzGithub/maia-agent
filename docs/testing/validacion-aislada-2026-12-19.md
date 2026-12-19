# Recuperación, carga y trazabilidad antes de RC

19 de diciembre de 2026. Base `59ccb5c` más los cambios locales. Los ensayos usaron PostgreSQL 17, datos sintéticos y proveedores simulados en proyectos desechables de Compose.

## Regresión completa de navegador

Tras los cambios en los bloqueos de citas, `MAIA_E2E_VIDEO=1 bash scripts/test-capture-browser.sh --browser <navegador>` pasó **26 de 26 pruebas en Chromium** y **26 de 26 en WebKit**, sin omisiones. Cada navegador usó una base nueva, Calendar simulado y Garage. La colección cubrió cuentas, fotos y video privado, captación y CRM, bajas de seguimiento, reserva y cambios de cita, catálogo HTML y acceso MCP. [Lanzador](../../scripts/test-capture-browser.sh) · [Pruebas](../../frontend/e2e)

## F2. Recuperación tras SIGKILL

Sin la corrección, la conversación siguió `running` y su trabajo siguió `doing` a los 180 s. La cita siguió `pending` con su operación `running` a los 181 s. Calendar simulado registró cero eventos.

El mantenimiento retira el trabajo de un worker sin señal reciente. Si la ejecución de conversación ya había empezado, conserva sus escrituras confirmadas, muestra que la respuesta se interrumpió y deja continuar con un mensaje nuevo. Si hay un turno más reciente en cola, se conserva. El turno retirado pierde permiso para escribir o publicar una respuesta tardía. Para las citas, un intento reemplazado pierde permiso para escribir, enviar o confirmar. El nuevo intento consulta Calendar si el envío anterior pudo salir. Si el proveedor no confirma el resultado, la cita pasa a revisión y conserva la ocupación.

El cronómetro se inició con base, cola, proveedor y **dos workers** disponibles después de matar al proceso original. [Ensayo repetible](../../scripts/test-worker-interruption.sh)

| Corte | Tiempo tras disponibilidad | Resultado |
| --- | ---: | --- |
| Conversación durante generación | 37 s | El visitante vio el aviso de interrupción. El siguiente mensaje recibió una sola respuesta. |
| Cita antes de transmitir | 77 s | Cita confirmada, un evento y una sola solicitud de creación. |
| Cita después de que el proveedor creó el evento | 77 s | Cita confirmada por consulta, un evento y una sola solicitud de creación. |
| Cita con resultado desconocido | 77 s | Cita en revisión, cero eventos y una sola solicitud de creación. |
| Seguimiento después de la aceptación del envío | 163 s | Intento y entrega en estado incierto, con una sola transmisión aceptada. |

La prueba roja de competencia dejó que el worker anterior enviara una segunda creación. Después de la corrección solo transmitió el worker vigente. La regresión de conversación reprodujo una escritura de nombre tardía y verificó su rechazo. PostgreSQL también comprobó dos mantenimientos concurrentes, un worker con señal vigente y un mensaje nuevo detrás de una ejecución interrumpida. [Contratos de Calendar](../../backend/tests/test_calendar_recovery_contracts.py) · [Contratos de conversación](../../backend/tests/test_turn_contract.py)

### Confirmación del prospecto tras reiniciar el worker

La repetición preparó propuestas sintéticas y confirmó cada una desde `/api/conversations/{id}/visits/confirm` con sesión y CSRF. Después de SIGKILL y de arrancar dos workers, se repitió la confirmación desde la sesión original. Los tres cortes tardaron **62 s** cada uno. El prospecto y el CRM mostraron la misma cita y la repetición conservó los IDs de los trabajos ya registrados. Calendar simulado recibió una sola solicitud de creación por caso. Los dos casos confirmados dejaron un evento cada uno y el caso incierto quedó en revisión con cero eventos. La variante de conversación con un segundo mensaje en cola también pasó en **74 s**, con una sola respuesta y sin mostrar el error anterior. [Lanzador](../../scripts/test-worker-interruption.sh) · [Prueba de la confirmación y su repetición](../../frontend/e2e/f2_visit.py)

En el mismo árbol se repitieron los otros cortes. En **59 s** terminó la ejecución de conversación interrumpida y el turno siguiente respondió una vez. En **122 s** el seguimiento quedó visible como incierto, con una sola transmisión aceptada por el proveedor simulado. Los retiros de foto tardaron **74,33 s** y **59,16 s** y conservaron la foto vigente. Los dos cortes de publicación automática se recuperaron en **73,22 s**, con una publicación y tres avisos por solicitud.

### Interrupción del worker al retirar una foto

El worker real de Procrastinate tomó un retiro pendiente por cada variante. La primera terminó con SIGKILL antes de borrar el archivo y la segunda después de borrarlo, todavía con el trabajo en curso. El mantenimiento detectó cada interrupción y dejó un trabajo fallido y un retiro completado. Desde el reinicio, los resultados tardaron **66,73 s** y **59,10 s**, respectivamente. La foto vigente conservó sus bytes, el propietario pudo descargarla y una sesión ajena recibió 404. Pasaron también las **28 pruebas focalizadas** de archivos, video, almacenamiento y recuperación. [Ensayo reproducible](../../backend/scripts/check_capture_file_worker_interruption.py)

### Interrupción del worker al publicar automáticamente

El ensayo con `SIGKILL` reprodujo dos trabajos que seguían en curso después de un mantenimiento. En el primer corte, PostgreSQL había revertido la publicación y la ficha seguía sin aparecer. En el segundo, PostgreSQL había confirmado la publicación y la ficha seguía visible. El mantenimiento ahora retira ambos trabajos interrumpidos y encola solo la publicación pendiente. Un trabajo con un worker activo conserva su ejecución. [Ensayo reproducible](../../backend/scripts/check_capture_publication_worker_interruption.py) · [Contratos](../../backend/tests/test_operational_work.py)

Ambos cortes pasaron en **51,31 s** desde el reinicio. Cada expediente conservó un acuerdo, una publicación y tres avisos de laboratorio. El corte posterior al commit conservó la ficha y sus avisos con un solo trabajo de publicación. El control completo aprobó **1 263 pruebas de backend**, con dos omisiones del modelo real, **137/137 escenarios** y **135/135 críticos**. F2-03 fija tres de las **336 variantes críticas**. La cobertura fue de **96,10 %** de líneas y **91,06 %** de ramas. Pasaron Ruff y el control de migraciones. [Matriz](escenarios-externos.json)

## F4. Perfil normal de navegador

El piloto inicial registró 250 muestras válidas y cinco lecturas que agotaron el plazo de 12 s. El p99 de propagación fue 7 566 ms. En el listado CRM, agregar 25 fichas elevó las consultas SQL de 12 a 112 en la prueba roja. La lectura por lote obtiene captación, cierre vigente y permiso privado sin aumentar las consultas por ficha local. La regresión comparó la proyección antes y después de agregar las fichas y verificó el acceso a las notas. [Regresión HTTP](../../backend/tests/test_responsibility_contracts.py)

El perfil usa 10 sesiones, 1 000 propiedades y 10 000 mensajes sintéticos en la VM local de Docker de 10 vCPU y 33,7 GB. Cinco sesiones alternan publicar y despublicar desde el CRM. Las otras cinco esperan el cambio sin recargar. La reacción mide del clic de confirmación al cierre del diálogo en el DOM. La propagación mide desde la respuesta HTTP hasta el cambio visible en la otra sesión. El ensayo registra los tiempos HTTP aparte. [Lanzador](../../scripts/test-browser-profile.sh) · [Medición](../../frontend/e2e/browser_profile.mjs)

La corrida optimizada completó **1 000 de 1 000 cambios** sin errores tras dos rondas de calentamiento por pareja. Cumplió los límites de Q8/Q10 en el recorrido de publicación y retirada de fichas locales.

| Medición | p99 | Peor observación |
| --- | ---: | ---: |
| Reacción visible al clic | 2 ms | 2 ms |
| Clic a respuesta HTTP | 80 ms | 127 ms |
| Propagación a la otra sesión | 2 036 ms | 2 110 ms |

### Captación y visitas en Chromium

El perfil usa cinco parejas de sesiones por recorrido. Cada pareja comienza con dos casos de calentamiento. La preparación deja la solicitud aprobada o la propuesta de visita vigente antes de medir. Cada clic usa un expediente distinto. El observador conserva la página de CRM y recibe el cambio mediante la actualización automática. [Lanzador](../../scripts/test-browser-journeys.sh) · [Medición](../../frontend/e2e/browser_journeys.mjs) · [Datos sintéticos](../../frontend/e2e/f4_journey_seed.py)

- En captación, el propietario pulsa «Aceptar exclusividad» y el asesor ve «Lista para publicar» en «Por atender».
- En visitas, el prospecto pulsa «Confirmar visita». El asesor ve la cita confirmada en la agenda y el prospecto ve la confirmación en su conversación. El doble de Calendar registra la recepción por separado. Al final se concilian solicitudes, operaciones completadas y eventos.

La reacción mide hasta que el botón pasa a ocupado o desaparece. La propagación mide desde el HTTP de la acción hasta el cambio renderizado en el CRM. El tiempo de Calendar mide desde el clic hasta la recepción por el doble. En 296 visitas el doble recibió la creación antes de que el navegador recibiera el HTTP inicial. Cada perfil usa una base nueva y el mismo volumen de inventario e historial, con diez casos adicionales de calentamiento.

| Recorrido | Muestras | Errores | Clic p99 / peor | HTTP p99 / peor | Propagación p99 / peor | Calendar p99 / peor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Captación | 1 000 | 0 | 2 / 2 ms | 477 / 766 ms | 1 967 / 2 288 ms | |
| Visitas | 1 000 | 0 | 1 / 1 ms | 532 / 669 ms | 2 152 / 2 744 ms | 526 / 1 119 ms |

Captación produjo 1 010 expedientes aceptados y 1 010 acuerdos, incluido el calentamiento. La repetición validó la carga de las cinco fotos antes de cada clic. En visitas, las 1 010 operaciones terminaron confirmadas. Calendar simulado recibió 1 010 solicitudes de creación y conservó 1 010 eventos, conciliados por ID con la base. Los dos recorridos cumplieron Q8/Q10 en el laboratorio.

Tras eliminar la adquisición duplicada de bloqueos al confirmar una visita, se repitió el perfil normal con 10 sesiones. Pasaron **1 000 de 1 000 mediciones sin errores**. El p99 y el peor caso fueron **1 / 1 ms** para reacción al clic, **451 / 693 ms** para HTTP, **2 170 / 2 351 ms** para propagación a CRM y **391 / 771 ms** hasta la recepción en Calendar simulado. Con el calentamiento, se conciliaron **1 010 citas, trabajos completados y eventos**, con un pico de cinco trabajos y cero pendientes. En el mismo proyecto aislado, el OpenAPI servido por el proxy coincidió con las 42 rutas versionadas y los tipos regenerados coincidieron byte a byte.

Las regresiones HTTP detectaron que al agregar 16 expedientes las listas de captación pasaban de 26 a 314 consultas. En agenda y prospectos, agregar 16 citas con historial y prospectos con interés elevaba el total de 13 a 61. La lectura agrupada mantuvo el número de consultas dentro del margen de dos y conservó la exclusividad, las fotos, los permisos, los intereses y el estado de la última operación. [Regresiones](../../backend/tests/test_responsibility_contracts.py)

Tras los perfiles, pasaron **1 086 pruebas de backend**, **111/111** escenarios modelados y **109/109** críticos. Se omitieron las dos pruebas opcionales del modelo real. La cobertura fue de **95,90 %** de líneas y **90,84 %** de ramas. Django no detectó cambios de migración.

### Publicación automática al aceptar la exclusividad

El perfil `capture-auto` usa cinco sesiones propietarias y cinco sesiones asesoras, con 1 000 propiedades y 10 000 mensajes sintéticos al iniciar. Cada propietario acepta una exclusividad con publicación ya autorizada. El worker toma el trabajo y el CRM debe mostrar «Publicada» en la misma página. Se mide por separado la reacción al clic, la solicitud HTTP de aceptación, el intervalo hasta que el CRM muestra la publicación y el intervalo hasta el evento de publicación automática en la base. La bitácora comprueba por expediente un acuerdo, dos hitos de publicación, un trabajo y tres avisos en los canales simulados. [Lanzador](../../scripts/test-browser-journeys.sh) · [Perfil](../../frontend/e2e/browser_journeys.mjs)

Pasaron **1 000 de 1 000 mediciones** con cero errores en Docker con 10 vCPU y 33,7 GB de RAM. Con los diez casos de calentamiento, la bitácora concilió **1 010 publicaciones visibles**, **1 010 trabajos completados** y **3 030 avisos**. Cada publicación dejó un correo archivado, un Telegram bloqueado y un WhatsApp simulado.

| Medición | p99 | Peor observación |
| --- | ---: | ---: |
| Reacción visible al clic | 1 ms | 2 ms |
| Clic a respuesta HTTP | 699 ms | 868 ms |
| Clic a evento de publicación del worker | 670 ms | 845 ms |
| Respuesta HTTP a «Publicada» en el CRM | 2 080 ms | 2 581 ms |

#### Publicación automática con 100 sesiones

El perfil `capture-auto-stress` abrió 50 sesiones de propietario y 50 de asesor en Chromium. Conservó el mismo inventario de 1 000 fichas y los 10 000 mensajes. Cada pareja ejecutó dos casos de calentamiento y dos medidos. Se usaron sesiones preparadas para concentrar la carga en captación y publicación. El estrés comprueba la conciliación de los efectos y el vaciado de la cola. Los límites temporales de Q10 corresponden al perfil normal.

Con el límite de 100 conexiones de PostgreSQL y sin reutilización de conexiones, se completaron 2 de las 100 mediciones. Hubo 171 lecturas con HTTP 500 y 135 con HTTP 503. Las cuatro publicaciones aceptadas durante toda la ejecución quedaron visibles con cuatro trabajos completados y 12 avisos. Con 160 conexiones y el mismo método, se completaron 69 mediciones. Hubo 38 lecturas con HTTP 500, 26 lecturas con HTTP 503 y una escritura con HTTP 503. La base confirmó 158 publicaciones con 158 trabajos completados y 474 filas de aviso. Falló el cotejo de los estados de aviso por canal. En ambas pruebas PostgreSQL registró que se había agotado el límite de conexiones.

Con `MAIA_F4_DB_POOL_MAX=40` en el backend del laboratorio, PostgreSQL conservó el límite de 100 conexiones. Pasaron **dos corridas de 100/100 mediciones** con cero errores. La última concilió las **200 publicaciones** y los **600 avisos** de los casos medidos y de calentamiento. El pico fue de **21 trabajos de publicación** pendientes o en ejecución. La primera lectura del cotejo final, a los **411 ms**, encontró la cola vacía. El p99 fue de **5 426 ms** para la respuesta HTTP y **5 332 ms** para que el CRM mostrara la publicación. [Lanzador](../../scripts/test-browser-journeys.sh) · [Grupos de conexiones en Django](https://docs.djangoproject.com/en/5.2/ref/databases/#connection-pool)

#### Confirmación de citas con 100 sesiones

El perfil `visit-stress` usa 50 prospectos y 50 asesores en Chromium con 1 000 propiedades y 10 000 mensajes sintéticos. Carga dos propuestas de calentamiento y dos medidas por pareja. El backend del laboratorio reutiliza hasta 40 conexiones y la base admite hasta 100. El worker y Calendar simulado registran los trabajos y los eventos por ID. [Perfil de navegador](../../frontend/e2e/browser_journeys.mjs) · [Preparación y comprobaciones](../../frontend/e2e/f4_journey_seed.py)

La primera corrida completó **100 de 100 mediciones**. Con el calentamiento, concilió **200 citas**, **200 trabajos completados** y **200 solicitudes de creación para 200 eventos**. La cola alcanzó 50 trabajos y la primera lectura del cotejo final, **553 ms** después de iniciarlo, la encontró vacía. Hubo dos respuestas HTTP 500 al leer el inventario del CRM. Durante la carga, PostgreSQL mostró solicitudes esperando el bloqueo de la fila de política de reservas.

| Medición | p99 | Peor observación |
| --- | ---: | ---: |
| Reacción al clic | 1 ms | 1 ms |
| Clic a respuesta HTTP | 27 936 ms | 28 681 ms |
| Respuesta HTTP a cita visible en el CRM | 38 991 ms | 39 045 ms |
| Clic a recepción en Calendar simulado | 38 733 ms | 39 177 ms |

Dos repeticiones también conciliaron las 200 citas y agotaron la cola. La segunda registró un HTTP 500 de lectura y la tercera registró seis en menos de 300 ms, durante la apertura simultánea del CRM. Next registró `ECONNRESET` al reenviar esas lecturas. El kernel del contenedor de Django registró 1 151 desbordamientos y 1 151 descartes en la cola TCP del servidor, que admitía 10 conexiones en espera.

Al ampliar la cola TCP a 256 solo en el laboratorio, desaparecieron los desbordamientos y los errores de lectura. Dos confirmaciones todavía recibieron HTTP 500 y el navegador registró 96 de 100 mediciones. Los 196 trabajos admitidos terminaron con 196 eventos y cero pendientes.

La confirmación ahora usa una sola transacción y adquiere una vez los bloqueos de la política y de la conversación. Antes, la confirmación tomaba ambos y volvía a pedirlos al guardar la reserva. La API del asesor conserva los mismos bloqueos y la operación sigue incluyendo su trabajo y avisos en la misma transacción. La prueba de regresión detectó el bloqueo duplicado. También pasó la prueba que enfrenta dos reservas por los mismos recursos. [Reserva](../../backend/datalayer/appointments.py) · [Regresión](../../backend/tests/test_booking_edge_contracts.py) · [Servidor del laboratorio](../../frontend/e2e/lab_web.py)

Con ambos cambios, se completaron **100 de 100 mediciones sin errores HTTP ni descartes TCP**. Los 200 trabajos, citas y eventos de Calendar simulado coincidieron y el pico volvió a ser de 50 trabajos. La primera lectura del cotejo final, a los 545 ms, encontró la cola vacía. El p99 fue **26 092 ms** para la respuesta HTTP, **35 002 ms** desde esa respuesta hasta verla en el CRM y **36 448 ms** desde el clic hasta la recepción en Calendar simulado. El control completo aprobó **1 264 pruebas**, **137/137 escenarios** y **135/135 críticos**, con dos pruebas del modelo real omitidas. Queda la medición en RC.

### Saturación HTTP y vaciado de cola

El perfil HTTP usó el mismo volumen de datos en otra base, Django `runserver`, PostgreSQL 17 y dos ranuras de un worker. Cada ruta intentó 1 000 lecturas medidas después del calentamiento. Los percentiles corresponden a respuestas exitosas. [Medición HTTP](../../frontend/e2e/http_profile.py)

| Sesiones | Ruta | Lecturas exitosas | p99 | Peor observación | HTTP 503 medidos / calentamiento |
| --- | --- | ---: | ---: | ---: | ---: |
| 10 | Catálogo | 1 000 | 65,80 ms | 68,89 ms | 0 / 0 |
| 10 | Conversación | 1 000 | 93,69 ms | 122,52 ms | 0 / 0 |
| 100 | Catálogo | 1 000 | 484,88 ms | 559,89 ms | 0 / 9 |
| 100 | Conversación | 1 000 | 1 210,71 ms | 1 363,96 ms | 0 / 9 |

Cada sesión envió un mensaje y repitió su identificador. Con 100 sesiones, siete mensajes recibieron 503 en ambos intentos. Los 93 admitidos recibieron exactamente una respuesta del modelo simulado. PostgreSQL registró `too many clients already` durante la saturación. La cola se vació en ambos perfiles y las lecturas dejaron cero mensajes nuevos o trabajos de conversación.

| Sesiones | HTTP 200 | HTTP 503 | p99 HTTP | Peor HTTP | Pico de trabajos | Respuestas finales | Duplicados | Vaciado de cola |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 20 | 0 | 166,79 ms | 166,79 ms | 10 | 10 | 0 | 6,05 s |
| 100 | 186 | 14 | 1 797,68 ms | 1 845,55 ms | 93 | 93 | 0 | 14,11 s |

La repetición con `max_connections=160`, configurado solo en el PostgreSQL desechable, eliminó los 503, incluido el calentamiento. Con 100 sesiones, la cola alcanzó 100 trabajos y se vació en 12,81 s. Los 100 mensajes admitidos recibieron una respuesta cada uno.

| Operación con 100 sesiones | HTTP 200 | p99 | Peor observación |
| --- | ---: | ---: | ---: |
| Lectura de catálogo | 1 000 | 477,92 ms | 567,27 ms |
| Lectura de conversación | 1 000 | 1 239,76 ms | 1 381,97 ms |
| Escritura de conversación y reintento | 200 | 1 809,10 ms | 1 830,55 ms |

## F1. Trazabilidad y variantes críticas

### Primera pasada de F1

La tabla registra **88 de 88 obligaciones** con referencias verificables a evidencia o al ensayo pendiente. Una prueba roja demostró que quitar del código y del reporte la misma variante crítica podía aprobar el control de escenarios. El control ahora detecta la omisión. La matriz fija 14 variantes por ID en los cortes de F2, los límites del código y los cambios durante la generación de seguimiento. [Obligaciones](../design/tdd-general-recorridos.md#evidencia-reutilizable-para-los-primeros-recorridos) · [Matriz de escenarios](escenarios-externos.json) · [Regresión del control](../../backend/tests/test_external_scenario_gate.py)

La repetición aprobó **1 084 pruebas de backend**, con dos omisiones del modelo real, **111/111** escenarios modelados y **109/109** críticos. Cobertura de **95,88 %** de líneas y **90,80 %** de ramas. Pasaron las 107 pruebas de frontend, las 22 de Chromium, los tipos, la compilación para producción y la lectura y escritura de una conversación por el proxy. Django no detectó migraciones nuevas.

### Segunda pasada de F1

El control de CI informa resultados por recorrido y exige declarar todos los IDs parametrizados de los escenarios críticos. Las pruebas rojas mostraron que antes se aceptaban una variante crítica sin declarar y un escenario sin recorrido. El control conserva el resultado por recorrido si falla una prueba fuera de la matriz, y la ejecución completa queda rechazada. [Control](../../backend/scripts/check_external_scenarios.py) · [Regresiones](../../backend/tests/test_external_scenario_gate.py)

La matriz registra **121 escenarios únicos**, **119 críticos** y **147 IDs parametrizados críticos únicos**. Los escenarios que acreditan más de un recorrido figuran en ambos. [Matriz](escenarios-externos.json)

| Recorrido | Escenarios aprobados | Críticos aprobados |
| --- | ---: | ---: |
| Cuenta y acceso | 18/18 | 18/18 |
| Propietario y CRM | 51/51 | 49/49 |
| Prospecto y asesor | 44/44 | 44/44 |
| Cierres | 5/5 | 5/5 |
| Inventario EasyBroker | 10/10 | 10/10 |
| Operación y continuidad | 7/7 | 7/7 |

La suite completa aprobó **1 096 pruebas de backend**, con dos omisiones opcionales del modelo real. Cobertura de **95,96 %** de líneas y **90,84 %** de ramas. Pasaron los tipos, las 107 pruebas de frontend, la compilación para producción y las 11 pruebas enfocadas de video. Django no detectó cambios de migración.

Pasaron 10 pruebas en Chromium. La recuperación rechazó enlaces usados, vencidos y emitidos antes del cambio de contraseña. Otra sesión no consumió un código válido, y el navegador retiró un borrador y un expediente abiertos al revocar el acceso correspondiente. Captación mostró la publicación en el expediente y una sola fila publicada en inventario. La regresión del filtro vacío reprodujo la pérdida de foco al limpiarlo con Enter. Con la corrección, el foco volvió al buscador y reaparecieron los resultados. [Cuentas](../../frontend/e2e/owner-account.spec.ts) · [Captación e inventario](../../frontend/e2e/owner-capture.spec.ts) · [Borradores](../../frontend/e2e/owner-draft.spec.ts)

Con PostgreSQL aislado, conversación y cita devolvieron 503 cuando se interrumpió el acceso a la cola. El rollback dejó vacías la vista HTTP y la cola observada desde otra conexión. Tras recuperar la cola, cada solicitud produjo un solo resultado y un único trabajo, incluso al repetir su identificador. En video, la sesión pública recibió 404 al caducar la exclusividad aunque la ficha conservaba su marca de publicación. La cuenta propietaria conservó el acceso. [Transacciones](../../backend/tests/test_operational_work.py) · [Video](../../backend/tests/test_capture_video.py)

En el corte físico del worker, el segundo mensaje ya estaba en cola cuando `SIGKILL` interrumpió la primera generación. Tras el reinicio con dos workers, la sesión recibió una sola respuesta al segundo mensaje en 68 s desde la disponibilidad. El turno anterior quedó registrado como interrumpido y la conversación salió de procesamiento. [Ensayo](../../scripts/test-worker-interruption.sh)

### Tercera pasada de F1

Un disparador de PostgreSQL hizo fallar la preparación del segundo aviso al aprobar una captación. La regresión roja recibió 500. Con la corrección, la API devolvió 503 y revirtió la revisión, el inmueble, el historial y el aviso que ya había preparado. Chromium conservó el responsable, las notas y la confirmación de la representación. Un reintento creó una sola aprobación y un aviso por correo, WhatsApp y Telegram. El historial mostró el bloqueo de Telegram y permitió reintentar el mismo aviso en el laboratorio sin crear otro. [Caso Chromium](../../frontend/e2e/owner-capture.spec.ts) · [Caso HTTP](../../backend/tests/test_operational_work.py)

Chromium reprodujo el MP4 original, subió un reemplazo y lo canceló después de que el procesador descargó el archivo. El procesador terminó FFmpeg después de la cancelación. La aplicación conservó y volvió a reproducir el original, devolvió el mismo rango de bytes y rechazó el acceso al reemplazo. Garage conservó solo el objeto original y la API rechazó su lectura desde una sesión anónima. La aceptación del bucket de AWS sigue pendiente. [Caso Chromium](../../frontend/e2e/owner-draft.spec.ts) · [Entorno de video](../../compose.e2e-video.yaml) · [Configuración de Garage](https://github.com/deuxfleurs-org/garage/blob/main-v2/doc/book/quick-start/_index.md)

El borrador rural conservó la descripción al cambiar el viewport de 390 × 844 a 844 × 390 antes de cargar el plano y las fotos. La aceptación de orientación en dispositivos físicos se mantiene separada. [Borrador D3](../../frontend/e2e/owner-draft.spec.ts)

Diez variantes del corpus conversacional cruzaron cinco municipios con renta y venta. Después de ocultar el importe, desapareció de la ficha mostrada y del contexto del modelo simulado. Tras retirar la oferta, la conversación mostró la alternativa vigente y dejó de proyectar la ficha retirada. [Corpus ampliado](../../backend/tests/test_q9_corpus.py) · [Matriz](escenarios-externos.json)

Pasaron **1 107 pruebas de backend**, con dos omisiones opcionales del modelo real. La matriz aprobó **123/123 escenarios**, **121/121 críticos** e incluyó **157 IDs parametrizados críticos únicos**. Cobertura de **95,97 %** de líneas y **90,87 %** de ramas. [Control por recorrido](../../backend/scripts/run_scenario_suite.py)

| Recorrido | Escenarios aprobados | Críticos aprobados |
| --- | ---: | ---: |
| Cuenta y acceso | 18/18 | 18/18 |
| Propietario y CRM | 53/53 | 51/51 |
| Prospecto y asesor | 45/45 | 45/45 |
| Cierres | 5/5 | 5/5 |
| Inventario EasyBroker | 10/10 | 10/10 |
| Operación y continuidad | 8/8 | 8/8 |

Al pasar por teclado del inventario del CRM a la agenda y volver, el filtro sin coincidencias y su estado vacío se conservaron. Al limpiarlo con Enter reaparecieron los resultados y el foco volvió al buscador. [Caso Chromium](../../frontend/e2e/owner-capture.spec.ts)

Pasaron las **25 pruebas de Chromium** con video habilitado, las pruebas unitarias y los tipos del frontend. La creación y lectura de una conversación atravesaron el proxy real con HTTP 200. Django no detectó migraciones nuevas. El flujo de CI activa el almacén desechable para que el caso de video se ejecute junto al resto. [Configuración de CI](../../.github/workflows/tests.yml)

### Cuarta pasada de F1

El control contrasta el inventario de Django con las pruebas HTTP y detecta si una ruta fuera de OpenAPI queda sin caso. La regresión roja identificó 11 rutas ausentes. Probamos los 40 métodos incompatibles, uno por ruta. Todos devolvieron 405 sin crear registros de negocio ni trabajos. En siete rutas que publican la cabecera `Allow`, se comprobó también su valor. [OPS-03](escenarios-externos.json) · [Contratos HTTP](../../backend/tests/test_http_workflows.py)

Al aceptar la exclusividad con publicación automática, un fallo después de insertar el trabajo revirtió la aceptación, el historial y el aviso. La API devolvió 503. Tras reintentar la solicitud y el trabajo, quedó una sola publicación. En el ingreso de WhatsApp, el mismo fallo revirtió el evento y el trabajo. Volver a presentar dos veces el lote sintético dejó un evento y un trabajo. [OPS-04](escenarios-externos.json) · [Publicación](../../backend/tests/test_operational_work.py) · [Ingreso de WhatsApp](../../backend/tests/test_webhook_edge_contracts.py)

Pasaron **1 121 pruebas de backend** con dos omisiones opcionales del modelo real. El control aprobó **125/125 escenarios**, **123/123 críticos** y fijó **197 IDs parametrizados críticos únicos**. La cobertura fue de **95,97 %** de líneas y **90,87 %** de ramas. Django no detectó cambios de migración. [Control de escenarios](../../backend/scripts/run_scenario_suite.py)

| Recorrido | Escenarios aprobados | Críticos aprobados |
| --- | ---: | ---: |
| Cuenta y acceso | 18/18 | 18/18 |
| Propietario y CRM | 54/54 | 52/52 |
| Prospecto y asesor | 46/46 | 46/46 |
| Cierres | 5/5 | 5/5 |
| Inventario EasyBroker | 10/10 | 10/10 |
| Operación y continuidad | 10/10 | 10/10 |

#### Reconexión del CRM bajo carga

Cinco propietarios actuaron en paralelo con cinco asesores, tras dos calentamientos por pareja y con 1 000 propiedades y 10 000 mensajes sintéticos. Los asesores abrieron una corrección y perdieron red. El indicador mostró que el conteo no estaba disponible. Mientras el propietario aceptaba la exclusividad, el asesor mantuvo su edición. Al volver la red, el indicador mostró el conteo vigente y el título conservó los cambios locales. Tras cancelar la edición, «Por atender» mostró «Lista para publicar». Una lectura HTTP confirmó la aceptación y el título original. El perfil simuló la indisponibilidad de Maps y comprobó la alternativa manual en cada edición. [Perfil reproducible](../../scripts/test-browser-journeys.sh) · [Comprobaciones de Chromium](../../frontend/e2e/browser_journeys.mjs)

Pasaron **1 000 reconexiones**, con cero errores inesperados. La bitácora concilió los **1 010 acuerdos aceptados**, incluidos los diez de calentamiento, y el perfil registró 1 010 alternativas manuales del mapa.

| Acción | p99 | Peor observación |
| --- | ---: | ---: |
| Volver a la red y recuperar el indicador | 957 ms | 963 ms |
| Cancelar la edición y ver la solicitud lista en «Por atender» | 1 034 ms | 1 060 ms |

### Quinta pasada de F1

El inventario de Django identificó **18 rutas manuales del CRM** con **26 combinaciones de método y ruta**. Cada combinación rechazó con 403 a un visitante y a un propietario autenticado. Un asesor enlazado pudo abrir la bandeja de captación y recibió 403 en las diez combinaciones de administración de equipo y EasyBroker. Las doce escrituras se probaron sin CSRF con sesión de administrador y recibieron 403. Con CSRF válido, cada una devolvió 422 tanto para JSON malformado como para un arreglo. Los rechazos mantuvieron `private, no-store` y los casos de sesión, rol y JSON comprobaron que no aparecieron registros ni trabajos nuevos. [OPS-05 y OPS-06](escenarios-externos.json) · [Casos HTTP](../../backend/tests/test_http_workflows.py)

Un fallo tras insertar el trabajo de seguimiento revirtió los intentos visibles en el CRM. Dos ciclos posteriores de mantenimiento dejaron un día vencido y un solo intento elegible. El procesador repetido produjo una sola entrega al proveedor simulado. El mismo control de CI incorpora la prueba de EasyBroker que conserva el punto de continuación si falla la cola antes de confirmar una observación. [OPS-07](escenarios-externos.json) · [Seguimiento](../../backend/tests/test_followups.py) · [EasyBroker](../../backend/tests/test_easybroker.py)

Pasaron **1 221 pruebas de backend** con dos omisiones opcionales del modelo real. El control aprobó **128/128 escenarios**, **126/126 críticos** y fijó **295 IDs parametrizados críticos únicos**. Cobertura de **95,97 %** de líneas y **90,87 %** de ramas. [Control de escenarios](../../backend/scripts/run_scenario_suite.py)

| Recorrido | Escenarios aprobados | Críticos aprobados |
| --- | ---: | ---: |
| Cuenta y acceso | 19/19 | 19/19 |
| Propietario y CRM | 56/56 | 54/54 |
| Prospecto y asesor | 47/47 | 47/47 |
| Cierres | 7/7 | 7/7 |
| Inventario EasyBroker | 13/13 | 13/13 |
| Operación y continuidad | 13/13 | 13/13 |

#### WebKit de escritorio

La corrida inicial en WebKit aprobó **24/25** casos, incluidos video con Garage, recuperación de citas y protección de consentimientos. D3 se detuvo al generar el PDF con una función exclusiva de Chromium. El caso prepara ahora un PDF sintético en el laboratorio y compara los bytes descargados con el archivo enviado. D3 pasó en las repeticiones enfocadas de WebKit y Chromium. La aceptación en dispositivos físicos sigue pendiente. [Caso D3](../../frontend/e2e/owner-draft.spec.ts)

### Sexta pasada de F1

Dos asesores mantuvieron sus sesiones abiertas mientras un administrador reasignó una captación con su oferta y un borrador de cierre. La bandeja, el historial, el cálculo previo del cierre, la propuesta y el resultado de la oferta aplicaron el nuevo alcance. El PDF conservó el mismo control de acceso. El asesor anterior recibió 403 en las rutas del CRM y 404 al pedir el PDF. Sus intentos de editar el cierre y rechazar la captación dejaron las revisiones intactas. El nuevo asesor pudo registrar una valoración. La edición del borrador de cierre siguió reservada al autor o administrador. [OPS-08](escenarios-externos.json) · [Prueba HTTP](../../backend/tests/test_http_workflows.py)

Pasaron **1 222 pruebas de backend** con dos omisiones opcionales del modelo real. El control aprobó **129/129 escenarios**, **127/127 críticos** y conserva **295 IDs parametrizados críticos**. La cobertura fue de **95,97 %** de líneas y **90,87 %** de ramas. La corrida integral de Chromium aprobó **25/25 casos** con el almacén de video desechable habilitado. [Control de escenarios](../../backend/scripts/run_scenario_suite.py) · [Laboratorio de Chromium](../../scripts/test-capture-browser.sh)

### Séptima pasada de F1

FILE-10 y FILE-11 incorporan el fallo al confirmar una foto, el fallo de almacenamiento al borrar la versión anterior y las interrupciones antes y después del borrado. EB-11 comprueba que una baja en origen conserva la caducidad hasta obtener una observación vigente, sin levantar la baja. Q9-02 fija la reproyección del historial y la comprobación antes del envío. GEO-06 incorpora las pruebas de ubicación exacta, aproximada y punto manual. FUP-16 fija los cuatro instantes alrededor de la ventana de envío en cada uno de los ocho días naturales. [Matriz y variantes](escenarios-externos.json)

En el proxy del laboratorio, `GET` y `HEAD` devolvieron 200, el tipo de contenido esperado y `private, no-store` tanto en `/robots.txt` y `/sitemap.xml` como en sus rutas Django bajo `/api/`. Las cuatro respuestas `HEAD` tenían el cuerpo vacío.

La colección completa aprobó **1 257 pruebas** con dos omisiones opcionales del modelo real. El [control](../../backend/scripts/check_external_scenarios.py) aprobó **135/135 escenarios** y **133/133 críticos**, con **329 variantes parametrizadas críticas** fijadas en la matriz. La cobertura fue de **96,09 %** de líneas y **91,01 %** de ramas. El control rechazó el reporte alterado después de eliminar de la colección y del JUnit la variante del instante de cierre del día 28. La [tabla de evidencia](../design/tdd-general-recorridos.md#evidencia-reutilizable-para-los-primeros-recorridos) conserva los vínculos de las 88 obligaciones y las aceptaciones pendientes.

WebKit de escritorio aprobó **25/25 recorridos** en la corrida completa con el almacén desechable de video. Incluyó D3 con el PDF sintético y A2 con conservación de las ocupaciones hasta que Calendar simulado confirmó la reprogramación y la cancelación tras perder sus respuestas. La aceptación en dispositivos físicos sigue pendiente. [Laboratorio](../../scripts/test-capture-browser.sh) · [Caso A2](../../frontend/e2e/prospect-visit.spec.ts)

### Octava pasada de F1

OPS-09 fija por separado las variantes de sitemap y robots. Desde una sesión anónima, GET y HEAD conservan el estado 200, el tipo de contenido y `private, no-store`. HEAD carece de cuerpo y ninguna de las dos solicitudes crea una cookie. Se comprobó el mismo contrato por el proxy web y por las rutas bajo `/api/`. [Prueba Django](../../backend/tests/test_publication.py) · [Prueba del proxy](../../frontend/e2e/public-inventory.spec.ts) · [Matriz](escenarios-externos.json)

La colección del árbol de trabajo posterior a `59ccb5c` aprobó **1 259 pruebas** de backend, con dos omisiones del modelo real, **136/136 escenarios** y **134/134 críticos**. La matriz fijó **331 variantes críticas parametrizadas**. La cobertura fue de **96,09 %** de líneas y **91,01 %** de ramas. Pasaron las 108 pruebas de frontend, el control de tipos y la compilación Linux. El proxy creó y leyó una conversación. OpenAPI coincide con la exportación anterior y Django no detectó migraciones. La aceptación en la candidata de RC queda pendiente.

Chromium aprobó **25/25 recorridos** con el almacén desechable de video. La retirada de la ficha actualizó el sitemap y conservó el contrato de HEAD antes y después del cambio, tanto para la URL pública como para la ruta bajo `/api/`. [Laboratorio de Chromium](../../scripts/test-capture-browser.sh) · [Caso de retirada](../../frontend/e2e/public-inventory.spec.ts)

### Novena pasada de F1

Q9-02 exige la prueba de escala del historial tanto para el chat como para la memoria del turno. Al pasar de uno a doce mensajes con la misma oferta importada, cada lector mantuvo las fichas visibles con un máximo de una consulta adicional. [Prueba de historial](../../backend/tests/test_easybroker.py) · [Matriz](escenarios-externos.json)

El laboratorio aprobó **1 260 pruebas** de backend, con dos omisiones del modelo real. Pasaron **136/136 escenarios** y **134/134 críticos**. La matriz fija **333 variantes críticas**. La cobertura fue de **96,09 %** de líneas y **91,01 %** de ramas. Pasaron Ruff, el control de migraciones y la prueba de escritura y lectura a través del proxy. OpenAPI coincidió con la exportación previa de 42 rutas. La aceptación en RC sigue pendiente.

### Evidencia reproducible de F1

La corrida local con base `59ccb5c` y cambios de trabajo aprobó **1 260 pruebas de backend**, con dos omisiones del modelo real. Pasaron **136/136 escenarios**, **134/134 críticos**, las 108 pruebas de frontend y el control de tipos. La matriz exigió 333 variantes críticas. La cobertura alcanzó **96,09 %** de líneas y **91,01 %** de ramas.

El verificador reprodujo el resultado con los archivos guardados. Rechazó un JUnit con el identificador de otra corrida y también rechazó la eliminación de la variante crítica de historial del chat tanto de la colección como del JUnit. El modo `--evidence-dir` conserva la matriz, la colección, el JUnit, el veredicto, la cobertura y las huellas de los cambios locales en un directorio nuevo. El flujo de CI declara el artefacto `scenario-evidence`. La ejecución contra una candidata de RC sigue pendiente. [Comando](../../backend/scripts/run_scenario_suite.py) · [Flujo de CI](../../.github/workflows/tests.yml)

## R03-07. Edición por teclado en escritorio

El recorrido abrió un borrador, vació «Municipio» y comprobó que Escape devolvía el foco al campo. Después corrigió el dato, confirmó el aviso de fotos insuficientes, abrió el selector con Espacio y guardó cinco imágenes sintéticas. Al retomar el borrador por teclado conservó la descripción y las fotos. Playwright cargó los archivos tras recibir el evento del selector.

La prueba detectó que el mensaje de validación se sumaba al nombre accesible de «Municipio». El mensaje conserva su posición visual y `aria-describedby` lo vincula como descripción del control. La prueba comprueba el nombre y la descripción tras cerrar el diálogo. [Prueba de navegador](../../frontend/e2e/owner-draft.spec.ts) · [Validación de formularios](../../frontend/src/shared/lib/form-feedback.ts)

Chromium y WebKit aprobaron los cinco recorridos de borradores por navegador. La prueba de teclado usó `Tab` en Chromium y `Opción+Tab` en WebKit para recorrer enlaces, botones y campos en macOS. También pasaron las 108 pruebas unitarias del frontend, los tipos y la compilación Linux. [Atajos de Safari](https://support.apple.com/guide/safari/keyboard-shortcuts-and-gestures-cpsh003/mac)

## D4. Caducidad del video en Garage

Maia emitió una URL de cinco minutos con el SDK real de S3 contra un Garage desechable. Al retirar la ficha, la ruta pública de Maia devolvió 404. Garage siguió sirviendo los mismos bytes con la URL emitida antes de la retirada, incluso en la lectura iniciada tres segundos antes del vencimiento. Dos segundos después del vencimiento, Garage la rechazó por antigüedad. La sesión propietaria obtuvo otra URL y descargó los mismos bytes con `private, no-store`.

El primer montaje recibió 404 porque el expediente sintético figuraba como publicado sin haber guardado el vínculo con el inmueble. El ensayo persistió ese vínculo y repitió la secuencia. La comprobación de IAM, CORS y restauración en el bucket autorizado de RC sigue pendiente. [Ensayo reproducible](../../backend/scripts/check_video_url_expiry.py)

### Recorridos en perfiles móviles emulados

El laboratorio de Playwright usó los perfiles iPhone 13 con WebKit y Pixel 7 con Chromium. Emuló pantalla y entrada táctil. En ambos perfiles, D3 conservó el texto en vertical y horizontal, sin desbordamiento. Después de interrumpir la carga, reintentó una imagen HEIC sintética y mostró la vista previa WebP de 240 × 320. El PDF, la primera foto y el precio guardado desde la segunda sesión conservaron sus valores. [Configuración](../../frontend/playwright.config.ts) · [Caso D3](../../frontend/e2e/owner-draft.spec.ts)

Pixel 7 aprobó siete recorridos, incluidos registro y recuperación, verificación del teléfono, publicación, reconexión del CRM, video y confirmación de cita. En iPhone se adaptó la comprobación a «Volver a solicitudes», porque el detalle del CRM ocupa la pantalla estrecha y oculta la bandeja mientras está abierto. Publicación y reconexión aprobaron al repetirlas. [Captación y CRM](../../frontend/e2e/owner-capture.spec.ts)

La confirmación de cita falló inicialmente en iPhone. Tras abrir la conversación desde una ficha, WebKit conservó 211 px de desplazamiento del documento y el toque en «Revisar número» llegaba al elemento `html`. Se trasladó el ancla `#conversacion` al comienzo de la página, conservando los enlaces de la ficha y del catálogo. El caso pasó en iPhone y Pixel emulados y en Chromium de escritorio. El prospecto verificó su celular, confirmó una sola cita con Calendar simulado, abrió el inventario y regresó al chat con la misma confirmación. Pasaron las 107 pruebas unitarias del frontend, los tipos y la compilación. [Caso de cita](../../frontend/e2e/prospect-visit.spec.ts) · [Ancla del chat](../../frontend/src/main-website/pages/Home.tsx)

### Catálogo público bajo carga

Diez sesiones de Chromium completaron **1 000 recorridos** sin errores, tras dos recorridos de calentamiento por sesión. Cada recorrido filtró por operación y municipio, abrió la segunda página sin repetir fichas y ajustó el filtro hasta mostrar cero coincidencias. La base tuvo 1 000 propiedades y 10 000 mensajes sintéticos. Los tiempos abarcan del clic a la comprobación del resultado visible. [Medición](../../frontend/e2e/browser_catalog_profile.mjs)

| Acción | p99 | Peor observación |
| --- | ---: | ---: |
| Buscar | 136 ms | 367 ms |
| Ver más propiedades | 140 ms | 159 ms |
| Mostrar cero coincidencias | 162 ms | 360 ms |

### Restauración en un servidor desechable

Se tomó una copia antes de confirmar un cambio y otra después. Se retiró el contenedor de origen. PostgreSQL restauró ambas en un contenedor nuevo, y la bitácora independiente rechazó la copia antigua porque faltaba la última revisión confirmada. La copia posterior recuperó título, revisión, PDF, credencial y permisos. El preflight volvió a rechazar un archivo ausente, un archivo corrupto, una clave ausente y un segundo procesador. La restauración y los controles de este primer caso sintético tardaron 3,74 s. [Ensayo](../../backend/scripts/check_restore_preflight.py)

La ampliación dejó la cita en cola en la copia antigua. El calendario simulado escribió el evento fuera de PostgreSQL y perdió la respuesta. La bitácora rechazó la copia antigua también por falta del estado durable de esa operación. La copia posterior conservó el identificador y la verificación pendiente. Tras esperar el plazo natural de reintento, el worker leyó una vez el evento existente. La segunda ejecución dejó el mismo evento, un solo aviso interno y una sola confirmación en el historial. La sesión restaurada del prospecto y la agenda del asesor mostraron la cita confirmada. Una sesión ajena recibió 404. La restauración y ambos controles tardaron **59,46 s**. F6 sigue abierto para repetir los recorridos completos con efectos externos reales en RC. [Criterio F6](../adr/0005-confirmacion-y-restauracion-sin-perdida.md)

El ensayo ampliado guardó en Garage un MP4 procesado por el worker y retiró el almacén de origen. En un almacén nuevo, el control rechazó primero el objeto ausente y luego un MP4 distinto con el mismo identificador. Tras restaurar el archivo correcto, su huella coincidió con la bitácora. La sesión propietaria recibió HTTP 206 con los bytes solicitados y la sesión ajena recibió 404. Un proveedor de correo simulado también dejó un recibo fuera de PostgreSQL antes de perder su respuesta. La copia atrasada fue rechazada por ese intento. En la vigente, repetir el recibo dejó una entrega visible en CRM y cero solicitudes de reenvío. Con la cita, el expediente, el PDF y el MP4, el ensayo tardó **59,56 s**. La aceptación de la restauración con el bucket y los proveedores de RC sigue pendiente. [Ensayo ampliado](../../backend/scripts/check_restore_preflight.py)

#### Restauración de una foto reemplazada

Con el árbol de trabajo posterior a `59ccb5c`, el ensayo guardó una foto girada y su retiro pendiente en la copia vigente. Tras retirar el servidor de origen, restauró PostgreSQL, archivos y Garage. La copia atrasada volvió a quedar bloqueada. Bajo el bloqueo de recuperación, el ensayo ejecutó dos veces la tarea restaurada. Solo desapareció el archivo anterior. La foto vigente coincidió con la huella de la bitácora y su URL devolvió 200 al propietario y 404 a una cuenta ajena.

La verificación terminó en **59,33 s**, incluida la recuperación de revisión, PDF, MP4 privado y permisos. Calendar y correo simulados se conciliaron sin reenvíos. F6 conserva la aceptación pendiente en la infraestructura y con los proveedores autorizados de RC. [Ensayo reproducible](../../backend/scripts/check_restore_preflight.py)

#### Controles previos al arranque restaurado

El ensayo ejecutó todos los retiros sobre el directorio restaurado y comprobó que el respaldo conservó el archivo anterior. Antes de servir tráfico rechazó una foto confirmada ausente o corrupta, un retiro pendiente ausente y una clave incorrecta de Calendar. El primer intento de la prueba falló al contar también los registros de auditoría eliminados en cascada. La repetición verificó la ausencia del trabajo por su identidad dentro de una transacción revertida.

Un segundo proceso independiente recibió el bloqueo mientras el primero mantenía la misma exclusión durante toda la recuperación. Pudo adquirirla después de terminar. El almacén restaurado siguió disponible hasta comprobar de nuevo la huella del MP4. En **61,30 s** se recuperaron el expediente, los archivos y los permisos, y se conciliaron la cita y el correo simulados sin reenvíos. La aceptación con procesos y proveedores de RC sigue pendiente. [Ensayo reproducible](../../backend/scripts/check_restore_preflight.py)

#### Sesión propietaria tras la restauración

El propietario inició sesión y abrió el borrador antes de que se confirmara la revisión posterior. Una vez retirado el origen, el ensayo abrió el expediente con las cookies de esa sesión. La cuenta ajena recibió HTTP 404 al abrir el expediente, el PDF y el MP4. La revisión que había quedado abierta recibió HTTP 422 y el servidor conservó el último cambio confirmado. Sobre la revisión recuperada, la API rechazó con HTTP 403 el guardado sin token CSRF y aceptó con HTTP 200 el guardado con el token previo al corte. Una lectura posterior devolvió la nueva revisión, el nuevo título y los mismos adjuntos. [Ensayo reproducible](../../backend/scripts/check_restore_preflight.py)

El ensayo completo terminó en **62,15 s**. La sesión del prospecto y la agenda del asesor mostraron la cita confirmada. El laboratorio registró una lectura de Calendar, un aviso interno y una entrega de correo conciliada, con cero reenvíos. Queda la aceptación en RC con la topología y los proveedores autorizados.

#### Cita conciliada por la cola restaurada

Un worker de Procrastinate tomó la cita de la cola de origen. Calendar simulado guardó el evento y perdió la respuesta. El trabajo terminó y la operación quedó pendiente de verificar. Tras restaurar la base, el ensayo comprobó que conservaba ese trabajo terminado. Cuando venció el plazo natural, el mantenimiento encoló la misma operación y otro proceso consumió el nuevo trabajo. La bitácora comprobó una sola lectura del evento existente, cero reenvíos, un solo aviso interno y la misma cita confirmada en la sesión original del prospecto y en el CRM. La ejecución completa terminó en **61,58 s**. [Ensayo reproducible](../../backend/scripts/check_restore_preflight.py)

#### Navegador contra la plataforma restaurada

El modo `--browser` construye Next.js en Linux, arranca Django sobre la base restaurada y ejecuta Chromium por el proxy. Usa contextos separados con las sesiones guardadas antes del corte. Comprueba que el propietario puede reabrir el borrador y obtener un rango del MP4 privado, que el prospecto y el asesor ven una sola cita confirmada con el mismo ID y que una sesión ajena recibe HTTP 404. Una solicitud de conversación sin sesión recibe HTTP 401. [Ensayo reproducible](../../backend/scripts/check_restore_preflight.py) · [Comprobaciones de navegador](../../frontend/e2e/browser_restore.mjs)

El ensayo terminó en **65,61 s** desde que se retiró la base de origen. Incluye los controles previos, el procesamiento de la cola, la comprobación en Chromium y el retiro del proxy. La construcción de la imagen se hizo antes del corte. Los dispositivos físicos y los efectos externos de RC requieren su propia ejecución.

#### Pérdida abrupta con réplica síncrona

La variante `--synchronous --browser` tomó la copia lógica anterior y creó una réplica física. La API confirmó el último guardado con HTTP 200 mientras PostgreSQL usaba `synchronous_commit=remote_apply`. El ensayo detuvo el primario con `docker kill`, comprobó que ya no estaba en ejecución y promovió la réplica. La recuperación usó la réplica y el respaldo de archivos de laboratorio. La copia lógica anterior quedó bloqueada porque omitía la revisión confirmada y las operaciones externas aceptadas. [Replicación síncrona en PostgreSQL 17](https://www.postgresql.org/docs/17/warm-standby.html#SYNCHRONOUS-REPLICATION) · [Ensayo reproducible](../../backend/scripts/check_restore_preflight.py)

En **65,67 s**, Chromium retomó el borrador y accedió al MP4 privado. La cola restaurada concilió la cita que ya había aceptado Calendar simulado y el recibo de correo se concilió con cero reenvíos. La última escritura confirmada modificaba el título. Los adjuntos se habían copiado antes del corte. Quedan por demostrar la durabilidad de archivos recién confirmados y la pérdida de infraestructura independiente en RC.

#### Foto confirmada después del respaldo

La API de captación recibió una foto después de copiar los adjuntos anteriores. Respondió HTTP 200 tras guardar la foto en un volumen con nombre y confirmar la revisión en PostgreSQL con réplica síncrona. Antes del corte se registró la huella SHA-256 de los bytes que devolvió la API. El laboratorio eliminó el contenedor que recibió la carga y perdió el primario. La réplica promovida conservó la nueva revisión, pero el respaldo anterior carecía de la foto y el preflight bloqueó la recuperación. Al montar el volumen superviviente en modo de solo lectura, se recuperaron los bytes con la misma huella. El volumen y la réplica estaban en el mismo host de laboratorio. [Ensayo](../../backend/scripts/check_restore_preflight.py) · [Persistencia de volúmenes con nombre](https://docs.docker.com/engine/storage/volumes/#named-and-anonymous-volumes)

La ejecución con `--synchronous --browser` terminó en **64,96 s**. Chromium descargó la foto restaurada por el proxy y verificó su huella. Una sesión ajena obtuvo HTTP 404. La cita y el correo simulados se conciliaron con cero reenvíos. Queda la recuperación con almacenamiento e infraestructura independientes y proveedores autorizados de RC. [Prueba de navegador](../../frontend/e2e/browser_restore.mjs)

#### Video listo justo antes del corte

El laboratorio terminó de codificar el MP4 después de confirmar la foto y, antes del corte, registró el identificador y la huella SHA-256 del video listo. Conservó los volúmenes de datos y metadatos de Garage al eliminar su contenedor y perder el primario de PostgreSQL. El ensayo comprobó que otro almacén vacío bloqueaba la recuperación y que el mismo identificador con bytes distintos también quedaba bloqueado. Un contenedor nuevo de Garage abrió los volúmenes supervivientes y devolvió el MP4 con la huella original. La bitácora conservó el identificador y la huella. [Ensayo](../../backend/scripts/check_restore_preflight.py) · [Persistencia de Garage](https://github.com/deuxfleurs-org/garage/blob/main-v2/doc/book/quick-start/_index.md)

La variante `--synchronous --browser` terminó en **62,89 s**. Chromium verificó la huella del MP4 completo, la respuesta parcial HTTP 206, la huella de la foto y el rechazo a una sesión ajena. La cita y el correo simulados se conciliaron con cero reenvíos. El ensayo con volcado lógico también pasó en **61,50 s**. Los volúmenes de Garage y la réplica compartían el host de laboratorio. [Prueba de navegador](../../frontend/e2e/browser_restore.mjs)

Después del cambio en los bloqueos de citas, la repetición síncrona con Chromium terminó en **60,81 s**. Recuperó la revisión, la foto y el video confirmados después del respaldo. La sesión original pudo guardar una revisión nueva y la sesión ajena recibió 404. Calendar simuló una sola lectura del evento existente y el correo se concilió por su recibo. Hubo cero reenvíos y un aviso interno de la cita. [Ensayo](../../backend/scripts/check_restore_preflight.py)
