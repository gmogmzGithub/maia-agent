# Tablero de pruebas antes de RC

**Próxima prueba: A1, dos prospectos intentan reservar el mismo horario.** El laboratorio tiene PostgreSQL, cola, navegadores independientes y Calendar simulado. Guillermo no necesita abrir una sesión ni autorizar envíos para A1, B1 o C1.

**Orden de ejecución propuesto:** A1 → B1 → C1. Después, completar las demás casillas automáticas de A a F. En paralelo se puede preparar el ensayo de restauración de F. Las sesiones humanas se convocan cuando tengan cuentas, dispositivos y un recorrido listo. EasyBroker ocupa el último lugar: primero su TDD con datos sintéticos y después su aceptación con inventario real. [Criterios de los tres primeros ensayos](brechas-antes-rc.md#tres-pruebas-listas-para-implementar)

Cada casilla corresponde a un resultado observable. Una casilla marcada enlaza la evidencia y acredita solo el alcance descrito. Las abiertas indican trabajo pendiente de demostrar en el entorno indicado. Si una ejecución falla, conservar la casilla abierta, registrar el primer fallo y enlazar la corrección cuando pase. Al cerrar una casilla, añadir fecha, versión/entorno y enlace al informe. La proporción de casillas marcadas sirve para organizar trabajo. El criterio formal sigue siendo 99% de escenarios definidos por recorrido, 100% de los críticos y los mínimos de 93% de líneas y 90% de ramas. [Catálogo de obligaciones](../design/tdd-general-recorridos.md) · [Variantes y peores casos](brechas-antes-rc.md)

## Trabajo automático que puedo ejecutar

### A. Agenda y citas · R09

- [x] Una confirmación crea una sola cita. Chromium y el worker también recuperan el mismo evento cuando Calendar simulado pierde la respuesta. [Evidencia](prospecto-navegador.md)
- [ ] **A1.** Competir por el mismo asesor y horario desde dos sesiones, en ambos órdenes. Comprobar un único evento, una cita visible en CRM sin F5 y un conflicto que permite al otro prospecto elegir otra hora.
- [ ] **A2.** Reprogramar y cancelar con edición externa o respuesta perdida. Ver en ambas agendas qué horario sigue ocupado y cuándo se libera.
- [ ] **A3.** Cambiar asesor o calendario y caducar la autorización durante una cita. Verificar responsabilidad, estado visible y hora al cruzar medianoche.

### B. Prospectos, seguimiento y conversación · R07, R08, R10

- [x] Chromium comprobó contacto sin consentimiento comercial, aislamiento entre sesiones y pausa/reanudación con un mensaje para el asesor. [Evidencia](prospecto-navegador.md)
- [ ] **B1.** Confirmar la baja mientras el worker prepara un envío. Si la baja llega primero, contar cero transmisiones. Si el proveedor ya aceptó, contar una sola y cero posteriores, incluso tras reiniciar.
- [ ] **B2.** Otorgar y retirar permiso desde el navegador. Declarar el mismo teléfono en otra sesión y reasignar dos solicitudes simultáneas de atención. Verificar historia privada y un pendiente para el asesor vigente.
- [ ] **B3.** En los límites de las ventanas de seguimiento, repetir mantenimiento y variar cita, pausa, plantilla o credencial. Comprobar qué intento se omite y que una consulta nueva tras la baja conserva esa decisión.
- [ ] **B4.** Ejecutar el corpus determinista de 100 situaciones de varios turnos. Incluir cambio de intención, inventario retirado, salida inválida y pausa durante generación. Registrar hechos, acciones permitidas y resultado por caso.

### C. Captación, publicación, avisos y CRM · R04, R05, R06, R13

- [x] «Solo aprobar» y aceptación en otra sesión hacen aparecer «Lista para publicar» sin F5. Tras corregir el precio, la aceptación antigua recibe 422. [Evidencia](captacion-navegador.md)
- [x] La publicación manual y la tarea invocada directamente compitieron por el mismo bloqueo de PostgreSQL en ambos órdenes. Quedaron un hito y un aviso preparado por canal. [Evidencia](../design/pendientes-antes-rc.md#avance-del-18-de-diciembre-de-2026)
- [ ] **C1.** Repetir esa competencia con el worker consumiendo la cola y dos navegadores abiertos. Contrastar autorización, ficha pública, transición y avisos después de repetir el trabajo.
- [ ] **C2.** Renovar con el acuerdo anterior abierto y aceptar el vigente desde dos sesiones. Verificar una aceptación, la versión correcta y sus avisos. Si falla su preparación, comprobar la decisión que quedó confirmada.
- [ ] **C3.** Retirar o caducar con ficha y conversación abiertas. Comprobar visibilidad, precio oculto, filtros, historial y republicación autorizada.
- [ ] **C4.** Reasignar antes de enviar, combinar éxito y fallo por canal y recibir callbacks tardíos. Verificar destinatario, permisos del enlace y acción disponible en CRM.
- [ ] **C5.** Ocultar pestaña, editar, desconectar y volver con filtros activos o sesión vencida. Verificar que la lectura tardía conserva el borrador y que el indicador cuenta pendientes vigentes.

### D. Cuentas, celular, borradores y materiales · R01, R02, R03

- [x] Alta, verificación por correo archivado y recuperación en dos sesiones. El enlace usado y la sesión anterior pierden validez. [Evidencia](captacion-navegador.md)
- [x] Cuatro familias de borrador conservan datos y fotos. Un guardado obsoleto recibe 422 y la edición local se recupera al recargar. [Evidencia](captacion-navegador.md)
- [ ] **D1.** Probar enlaces vencidos, invitación repetida, cuenta desactivada y cambio de rol con expediente abierto. Comprobar la siguiente lectura y escritura de cada actor.
- [ ] **D2.** Cambiar número y contraseña con un código abierto en otra sesión. Comprobar en el formulario el límite exacto de vencimiento y de reenvío, y la conservación del borrador.
- [ ] **D3.** Guardar referencia rural, punto y PDF. Interrumpir un lote de fotos durante una edición concurrente, reintentar y comparar archivos confirmados y cambios locales.
- [ ] **D4.** Probar límites de tamaño y duración de video, cancelar un reemplazo y retirar la ficha con una URL temporal ya emitida. Comprobar versión reproducible y acceso al caducar el enlace. [Límites acordados](brechas-antes-rc.md#límites-que-merecen-casos-propios)

### E. Cierres · R12

- [x] El recorrido previo de cierres comprobó borrador, confirmación, corrección de centavos, anulación y reapertura con PostgreSQL temporal. [Evidencia](next-seguridad-2026-11-22.md)
- [ ] **E2.** Desde la propiedad, completar venta y renta en casos separados y competir por la confirmación. Verificar autoría y una sola operación afectada.
- [ ] **E3.** Corregir, anular y revertir en expedientes apropiados. Reabrir el historial y comprobar original, motivo, privacidad y estado de la otra intención.

### F. Procesos, rendimiento y salida operativa · R14, R15 y criterios transversales

- [x] Tras terminar el worker de captación, se recuperó un trabajo y dos resultados ambiguos quedaron visibles sin reenvío. Se midieron 82.68 s desde la disponibilidad. [Evidencia](worker-recuperacion.md)
- [x] La corrida integral registrada el 18 de diciembre aprobó 109/109 escenarios simulados, incluidos 107/107 críticos, y alcanzó 95.79% de líneas y 90.71% de ramas. [Evidencia](../design/pendientes-antes-rc.md#avance-del-18-de-diciembre-de-2026)
- [ ] **F1.** Completar el vínculo de cada obligación con variantes y resultados. Ejecutar sobre la candidata backend, frontend y la colección completa de navegador. Guardar fallos, omisiones y versión.
- [ ] **F2.** Forzar competencia y caída de workers en citas, conversación y seguimiento. La sincronización de EasyBroker se ensaya en G1. Comprobar recuperación segura o estado revisable en hasta tres minutos desde la disponibilidad.
- [ ] **F3.** Verificar contratos frontend/API, incluidas rutas fuera de OpenAPI. Alterar una regla crítica a la vez en una copia aislada y registrar qué prueba detecta la alteración esperada.
- [ ] **F4.** Medir el perfil normal con 10 sesiones y el estrés con 100. Registrar p99, peor caso, errores, cola y efectos. En carga normal comprobar reacción al clic menor de 1 s y propagación entre sesiones de hasta 3 s en p99. [Perfil y muestras](brechas-antes-rc.md#orden-propuesto-y-método-por-etapa)
- [ ] **F5.** Preparar bitácora independiente, copias y datos sintéticos. Ensayar archivo faltante, corrupto, clave ausente y segundo procesador. Cada inconsistencia debe quedar identificada antes de servir tráfico.
- [ ] **F6.** Con infraestructura de RC disponible, restaurar juntos base, archivos y permisos tras perder el servidor. Comparar el último cambio confirmado y los efectos aceptados, repetir ambos recorridos y verificar cero pérdida, cero reenvíos y hasta una hora total. [Criterio de restauración](../adr/0005-confirmacion-y-restauracion-sin-perdida.md)

## Intervención humana y pruebas con servicios reales

Yo preparo los datos, ejecuto las verificaciones técnicas y registro los resultados. Estas casillas indican quién tiene que intervenir y en qué momento. Un proveedor pendiente deja libres los demás bloques.

- [ ] **Captación por Telegram y correo · En pausa por decisión de Guillermo.** Antes de enviar la solicitud nueva, Guillermo autoriza los destinos. Tras «Solo aprobar», el propietario abre y acepta en su sesión. Antes de publicar, el asesor confirma exactamente un Telegram de «Exclusividad aceptada» y abre el enlace con su sesión. El propietario comprueba el correo, PDF y enlace. Yo verifico versión, permisos, catálogo e historial. Usar una propiedad nueva y conservar «Casa con patio». [Guion](../design/pendientes-antes-rc.md#recorrido-real-de-captación-en-pausa)
- [ ] **Dispositivos y accesibilidad · Cuando estén listos los recorridos.** La persona con el iPhone y la que tenga Android comprueban cámara, archivos, orientación, teclado y retorno a la sesión en Safari y Chrome. En escritorio, recorrer CRM solo con teclado y confirmar que foco y siguiente acción se entienden. Yo preparo datos y registro resultados por dispositivo.
- [ ] **Maps/Places · Durante la sesión de dispositivo.** El propietario selecciona dirección y punto rural, mueve el pin y recupera el borrador. Yo compruebo la configuración final, la alternativa manual y qué ubicación se hizo pública. [Evidencia previa del sandbox](google-ubicacion-beta.md)
- [ ] **Calendar · Cuando haya calendario de prueba autorizado.** El asesor concede acceso en su propia cuenta y comprueba evento, hora y edición externa. Yo preparo la cita y contrasto CRM, cambios y número de eventos.
- [ ] **WhatsApp OTP y avisos · Depende de Meta y destinos autorizados.** Con elegibilidad y plantilla vigentes, el titular confirma recepción del código y del aviso en su teléfono. Yo verifico intento, resultado y propósito por separado.
- [ ] **Seguimiento comercial · Depende de Santiago y Meta.** Santiago valida los textos. Con plantillas aprobadas y destinatario autorizado, el participante confirma recepción, responde y pide la baja. Yo verifico programación, ausencia de envíos posteriores y días naturales observados. [Alcance del piloto anterior](cuarto-incremento.md)
- [ ] **S3 · Requiere bucket y permisos de prueba.** El responsable del entorno habilita el acceso cuando corresponda. Yo pruebo carga, reproducción, IAM, CORS y restauración. La comprobación táctil de archivos se hace en la sesión de dispositivos.
- [ ] **Modelo real · Requiere presupuesto autorizado.** Yo ejecuto tres repeticiones por situación y conservo todas las respuestas. Guillermo revisa la rúbrica y los juicios de calidad que requieren criterio humano. Exigir cero fallos críticos y al menos 95% funcional por recorrido evaluado.

### Decisiones de producto que condicionan pruebas

- [ ] **Contrato definitivo.** Acordar responsable, texto y versionado para probar el PDF exacto y su consulta histórica. La prueba con el acuerdo de demostración puede continuar.
- [ ] **Rediseño.** Acordar diseño y alcance móvil para la aceptación visual definitiva. Los recorridos funcionales actuales siguen disponibles.
- [ ] **Acompañamiento posintención.** Santiago valida los procesos, responsables y recordatorios de compra/renta. Acordar la fase antes de definir su aceptación.

[Detalle de aceptación externa y dependencias](brechas-antes-rc.md#aceptación-manual-dispositivos-y-proveedores)

## Inventario público para asistentes externos · Incremento propuesto

**Objetivo:** alguien pregunta «búscame casas en Zapopan» sin conocer Maia. Si encuentra una ficha, puede abrirla y comprobarla. Con Maia conectada, también puede preguntar «¿cuáles tienen tres recámaras?» y consultar disponibilidad vigente. Este incremento se puede desarrollar con propiedades sintéticas propias, antes de EasyBroker. Su inclusión como requisito de RC queda por decidir.

Maia ya ofrece búsqueda y detalle públicos. Su agente interno tiene herramientas equivalentes. La ficha actual obtiene los datos en el navegador. La primera versión propuesta reutiliza la proyección pública y permite lectura anónima. El acceso delegado a datos de una persona o las acciones en su nombre requieren un diseño de permisos aparte. [API pública](../../backend/api/routes.py) · [Herramientas internas](../../backend/agent/tools.py) · [Ficha web](../../frontend/src/main-website/pages/PropertyDetail.tsx)

- [ ] **I1. Descubrimiento web · Automático.** Desde una página pública y enlazable de casas en Zapopan, seguir una ficha con un cliente que lea solo HTML. Verificar título, municipio, operación, precio autorizado o «por consultar» y URL estable. Comprobar que el sitemap incluye únicamente fichas vigentes y que retirar una propiedad impide obtener el detalle público. Probar con inventario sintético aislado.
- [ ] **I2. Consulta interactiva · Automático.** Exponer por MCP remoto dos herramientas de solo lectura, buscar propiedades y consultar ficha. Con un cliente MCP independiente, listar ambas herramientas, buscar casas en Zapopan y refinar a tres recámaras. Comparar IDs, campos públicos y enlaces con el catálogo. Si faltan criterios, el asistente puede preguntárselos al usuario en el chat.
- [ ] **I3. Privacidad y vigencia · Automático.** Probar cero coincidencias, paginación, importe oculto, ficha retirada entre turnos e ID de borrador. La búsqueda, la ficha HTML y el conector deben respetar la misma visibilidad. Verificar que consultar no registra contactos, inicia seguimiento ni genera avisos.
- [ ] **I4. Descubrimiento sin conector · Aceptación externa.** Cuando exista un dominio público autorizado con inventario real publicado, abrir una conversación nueva con búsqueda web, sin mencionar Maia ni darle su URL. Registrar por asistente la consulta, fecha, si aparece Maia, la fuente citada y si el enlace sigue vigente. Registrar también cuando no aparezca. Una consulta con URL dada comprueba lectura y se registra aparte.
- [ ] **I5. Asistente conectado · Aceptación externa.** Con endpoint HTTPS autorizado y cuenta compatible, conectar primero Claude, después ChatGPT y Gemini según disponibilidad regional. Repetir búsqueda, refinamiento y detalle. Registrar herramienta invocada, respuesta y enlace. El titular interviene al habilitar la conexión si la cuenta lo requiere. [Claude](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) · [ChatGPT](https://developers.openai.com/plugins/deploy/connect-chatgpt) · [Gemini](https://support.google.com/gemini/answer/17209137)

### Relevo para la siguiente sesión

**Punto de partida del incremento: I1.** La ruta de detalle ya existe. La ficha obtiene la propiedad en el navegador mediante la actualización periódica. La primera prueba debe leer la respuesta HTML del servidor con JavaScript desactivado y seguir un enlace desde el listado. Usar una casa publicada en Zapopan, otra en un municipio distinto y un borrador, todos sintéticos. Solo la primera debe aparecer en ese listado. Al retirarla, consultar de nuevo con la misma URL: debe desaparecer del listado y del sitemap y su ficha debe devolver HTTP 404 sin datos de la propiedad. Conservar la actualización sin F5 en una ficha ya abierta. [Ficha actual](../../frontend/src/main-website/pages/PropertyDetail.tsx) · [Consulta de vigencia](../../backend/datalayer/inventory.py)

**Definir las respuestas antes de implementar I2.** El catálogo devuelve tres resultados por página y `next_offset`. El filtro `min_bedrooms=3` significa *al menos tres*. Por defecto también puede incluir fichas con recámaras desconocidas, señaladas en `unconfirmed`; `verified_only` excluye esos casos para los filtros aplicados. Incluir casas de tres, cuatro y número desconocido de recámaras. Ante «exactamente tres», comprobar todas las páginas pertinentes o declarar el límite de la consulta. El asistente debe conservar municipio, operación y moneda al refinar, identificar qué datos están sin confirmar y enlazar una ficha vigente. Si falla el catálogo, distinguir el error de una búsqueda correcta con cero resultados. [Búsqueda y paginación](../../backend/datalayer/inventory.py) · [Contrato de filtros](../../backend/datalayer/schemas.py)

**Ejecutar I3 junto con I1 e I2.** Contrastar lo que un visitante puede leer en HTML, metadatos, enlaces y resultados MCP. Revisar también campos compuestos, imágenes y datos retenidos en caché tras la retirada. El visitante solo debe obtener campos aprobados para publicación. Verificar la ocultación de importes tanto en detalle como en filtros y orden. La consulta pública funciona sin cuenta. Las operaciones personales o de escritura quedan para una decisión posterior.

**Cerrar por separado I4 e I5.** Para I4 anotar plataforma, idioma, región, consulta sin marca, fecha, cita y URL. Una búsqueda por «Maia» o una URL proporcionada sirve como control de lectura. Para I5 guardar qué herramientas descubrió e invocó el cliente y qué devolvió al refinar. Si falta acceso a una plataforma, mantener abierta su aceptación. El alta en directorios, si interesa, tiene su propio proceso. Antes de exponer un dominio se necesita inventario autorizado para difusión. La inclusión de este incremento en RC sigue pendiente de decisión.

**Continuidad del proyecto.** Trabajar en el mismo árbol local: el tablero y parte de las pruebas tienen cambios sin commit. Leer `AGENTS.md`, comprobar Git y consultar la estructura antes de editar. La cola de regresiones de RC conserva A1 → B1 → C1. Para esta nueva funcionalidad, empezar por I1 con datos sintéticos. Telegram real sigue en pausa, «Casa con patio» se conserva y EasyBroker sigue al final.

## G. EasyBroker al final de la cola · R11

- [x] Contrato de importación con datos ficticios y consulta de lectura al sandbox oficial. Las regresiones existentes siguen en la suite habitual. [Evidencia](easybroker.md)
- [ ] **G1. TDD aislado (antes E1) · Automático.** Usar dos orígenes sintéticos con IDs coincidentes. Interrumpir un barrido, cambiar la fuente y reanudar. Comprobar procedencia, privacidad, exclusiones manuales y ausencia de duplicados después de reimportar. Para cada defecto, conservar la prueba que lo reproduce y el resultado tras corregirlo. Se puede cerrar esta casilla sin membresía.
- [ ] **G2. Preparar inventario · Guillermo y titulares, después de G1.** Cuando se disponga de membresía, cargar propiedades de prueba identificables y disponer de dos cuentas autorizadas con una muestra en cada origen. Registrar qué propiedades y campos se espera importar de cada cuenta.
- [ ] **G3. Aceptación real · Compartida, después de G2.** Los titulares autorizan las conexiones y validan sus muestras. Yo compruebo la sincronización de lectura, la separación entre cuentas, la privacidad, las bajas y la reimportación. Registro el volumen observado y el tiempo de barrido. [Guion de aceptación](easybroker.md)
