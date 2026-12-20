# Catálogo de recorridos para el TDD general

Estado: **catálogo inicial aprobado con el diseño general**. Los 109 escenarios
de la matriz externa conservan su identidad y resultado. La tabla final registra
los primeros vínculos con la evidencia existente. [Diseño general](tdd-general.md).

El [análisis por recorrido](../testing/brechas-antes-rc.md) contrasta las obligaciones con las pruebas existentes y detalla los casos normales, límites y fallos pendientes de aceptación.

Cada fila define una obligación comprobable. Al implementar, se registrarán sus
variantes de actor, estado, datos y tiempo, los IDs esperados de colección y las
pruebas asociadas. Las situaciones nuevas que descubra la exploración ampliarán
el inventario; no se descartarán para preservar un porcentaje.

`C` significa crítico conforme a Q4. `F` significa funcional no crítico: el caso
solo admite ese nivel si no bloquea el recorrido ni oculta una acción necesaria.
Un resultado de proveedor puede quedar pendiente o incierto cuando así lo exige
la evidencia. Esa clasificación correcta no equivale a completar la acción.

## R01. Cuentas, sesiones y acceso al equipo

Actores: propietario, visitante, asesor y administrador. Fronteras: pantallas de
acceso/recuperación, sesión y API de cuentas/equipo. Invariante: identidad,
sesión, rol y responsabilidad no son intercambiables.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R01-01 | Registrarse, verificar correo y recuperar el trámite tras cerrar sesión | Recuperar únicamente las solicitudes propias; conservar lo guardado y el siguiente paso | C |
| R01-02 | Abrir un enlace de recuperación usado, vencido o emitido antes de cambiar contraseña | No conceder acceso; permitir iniciar una recuperación válida | C |
| R01-03 | Invitar a una cuenta existente, repetir invitación o aceptar desde otra identidad | Conservar la identidad y los vínculos correctos; impedir reutilización o sustitución no autorizadas | C |
| R01-04 | Cuenta desactivada o rol cambiado mientras otra pestaña sigue abierta | Revalidar el acceso en la siguiente acción; no conservar permisos por una pantalla antigua | C |
| R01-05 | Otro propietario o asesor no asignado modifica un identificador conocido | No exponer datos ni ejecutar cambios fuera de su alcance | C |

## R02. Posesión del celular

Actores: propietario y prospecto. Fronteras: formulario, API de verificación,
adaptador de autenticación y acciones que requieren prueba de posesión.
Invariante: conocer un número no acredita posesión ni consentimiento comercial.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R02-01 | Iniciar y confirmar un código desde su sesión original | Confirmar solo el número y propósito correspondientes; no habilitar seguimiento por ese hecho | C |
| R02-02 | Confirmar desde otro navegador, tras cambiar contraseña o candidato | Rechazar la prueba obsoleta sin consumir una prueba válida ajena | C |
| R02-03 | Código correcto antes, exactamente en y después de vencer | Aplicar el límite documentado; un código vencido no autoriza el trámite | C |
| R02-04 | Dos solicitudes simultáneas, fallos sucesivos y cambio de sesión | Mantener límites y revocaciones; no multiplicar envíos ni reiniciar el contador indebidamente | C |
| R02-05 | Recibo malformado, respuesta perdida o código recibido con resultado HTTP incierto | No afirmar envío sin evidencia; aceptar la posesión únicamente al confirmar el código válido | C |
| R02-06 | Deshabilitar simulación o arrancar fuera de desarrollo | No aceptar evidencia simulada como prueba real ni exponer códigos de desarrollo | C |

## R03. Captura, borrador, ubicación y materiales

Actores: propietario y equipo autorizado. Fronteras: formulario completo,
guardado de borrador, carga, consulta y reproducción autorizadas. Invariante:
un fallo parcial no borra material confirmado ni publica ubicación privada.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R03-01 | Guardar, recargar, cerrar sesión y recuperar en otra sesión autorizada | Conservar datos y archivos confirmados; distinguirlos de cargas locales aún pendientes | C |
| R03-02 | Dos pestañas editan una revisión; una guarda después de la otra | Detectar el conflicto, conservar la versión guardada y permitir recuperar la edición local sin sobrescribir silenciosamente | C |
| R03-03 | Parte de un lote falla, se pierde respuesta y se reintenta | Reconciliar lo ya guardado, conservar identidad del intento y no duplicar archivos válidos | C |
| R03-04 | Cambiar municipio/colonia o fallar Places tras colocar el punto | Mantener una ubicación coherente y alternativa manual; no inventar componentes ni exponer el punto privado | C |
| R03-05 | Reemplazar/cancelar video durante carga, conversión o escritura tardía | Conservar el video válido anterior hasta completar el reemplazo; no dejar público material retirado | C |
| R03-06 | Leer archivo/video por otro usuario o con exclusividad/publicación caducada | Aplicar autorización vigente y rangos válidos; no filtrar objetos ni diagnósticos privados | C |
| R03-07 | Editar con teclado, orientación móvil y errores de validación | Campos y siguiente paso accesibles; conservar datos; diferenciar error de formulario de fallo opcional del mapa | C |

Las pruebas sintéticas no sustituyen archivos grandes, HEIC, arrastre entre
aplicaciones ni reproducción en los dispositivos físicos acordados.

## R04. Revisión, opinión de valor y exclusividad

Actores: propietario, asesor asignado y administrador. Fronteras: solicitud en
CRM, acuerdo del propietario y acciones de revisión. Invariante: revisión,
aceptación expresa y publicación son hechos distintos.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R04-01 | Enviar incompleto o sin la verificación requerida | Conservar borrador y señalar lo que falta, sin afirmar envío a revisión | C |
| R04-02 | Aprobar y abrir el aviso o enlace del acuerdo | Mostrar la versión y datos correspondientes; abrirlo no acepta el acuerdo | C |
| R04-03 | Modificar datos comerciales o renovar mientras el propietario conserva una pantalla anterior | Invalidar la aceptación obsoleta y exigir la revisión/aceptación vigentes | C |
| R04-04 | Doble clic o dos sesiones aceptan la misma versión | Conservar una aceptación y sus efectos identificables; no duplicar acuerdos ni avisos | C |
| R04-05 | Cambiar asesor, pedir corrección o comunicar una opinión de valor | Responsabilidad y siguiente paso visibles; al propietario solo contenido expresamente comunicado | C |
| R04-06 | Falla la preparación de avisos durante una modificación comercial | Mantener atomicidad de la decisión y trabajo durable; no dejar un éxito aparente sin el trabajo asociado | C |

## R05. Publicación e inventario público

Actores: equipo, propietario y visitante. Fronteras: inventario CRM, catálogo,
ficha y respuestas del agente. Invariante: solo se ofrece información vigente y
autorizada; la historia conserva hechos sin divulgar material que perdió permiso.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R05-01 | Publicar sin aceptación/aprobación vigentes o desde una revisión antigua | Impedir publicación y explicar el requisito al actor que puede resolverlo | C |
| R05-02 | Publicar manualmente y por trabajo automático en competencia | Una transición efectiva, avisos sin duplicación y estado sincronizado entre propietario/CRM | C |
| R05-03 | Despublicar, vencer o retirar mientras existe una ficha abierta | Excluir de nuevas consultas y revalidar acciones; conservar historial autorizado sin datos privados vigentes indebidamente | C |
| R05-04 | Repetir publicación vigente y republicar tras una retirada de publicación válida | La primera repetición no crea un cambio; la transición posterior sí conserva su identidad propia | C |
| R05-05 | Filtrar, ordenar o abrir una oferta con precio oculto | No deducir ni exponer el importe por filtros, orden, ficha o conversación | C |
| R05-06 | Buscar y combinar filtros sin coincidencias | Mostrar resultados coherentes y forma de ajustar la búsqueda; nunca inventar una oferta | F |

R05-06 pasa a crítico si presenta información falsa o impide continuar.

## R06. Avisos, audiencias y pendientes

Actores: propietario, asesor y administrador. Fronteras: cambios del expediente,
workers, callbacks y proyección de avisos/pendientes. Invariante: cada hecho y
canal conservan su resultado; informar no ejecuta la acción comercial pendiente.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R06-01 | Cada actualización del inmueble o expediente | Preparar correo y WhatsApp del propietario y el aviso pertinente del equipo, con contenido y finalidad propios | C |
| R06-02 | Éxito de un canal y fallo, bloqueo o incertidumbre de otro | Mostrar resultados independientes y la acción autorizada; no ocultar el fallo anterior por un éxito distinto | C |
| R06-03 | Callback firmado antes de HTTP, repetido, tardío o desordenado | Correlacionar intento/destinatario y conservar el hecho más fuerte sin duplicar envíos | C |
| R06-04 | Proceso terminado después de transmitir | Recuperar o dejar incierto según evidencia; no interpretar falta de respuesta como permiso de reenvío | C |
| R06-05 | Cambia asesor, teléfono, aprobación o pertinencia antes del envío | Entregar solo al destino autorizado vigente u omitir/bloquear el aviso obsoleto | C |
| R06-06 | Fallo conocido reintentable frente a rebote, queja o resultado incierto | Ofrecer únicamente la acción segura correspondiente, sin regenerar ni reenviar a ciegas | C |
| R06-07 | Telegram apunta a grupo o asesor sin acceso al expediente | No transmitir contenido privado; el enlace no concede permisos adicionales | C |

La política de clasificación temporal se medirá contra Q11, conservando la
distinción entre disponibilidad del proceso y respuesta del proveedor.

## R07. Conversación, búsqueda y presentación del agente

Actores: prospecto y equipo cuando interviene. Fronteras: chat, harness,
herramientas autorizadas y mensaje/presentación visibles. Invariante: responder
con hechos permitidos y no anunciar efectos o controles que no existen.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R07-01 | Petición vaga, varios requisitos o cambio de intención entre turnos | Aclarar solo lo necesario y consultar el contexto vigente sin atribuir preferencias inventadas | C |
| R07-02 | El modelo devuelve texto libre, JSON inválido, herramienta desconocida o varias acciones incompatibles | El harness rechaza/repara conforme al contrato sin ejecutar efectos especulativos | C |
| R07-03 | Cambian permisos o disponibilidad durante generación | No publicar una respuesta construida sobre hechos que ya no están autorizados | C |
| R07-04 | Entradas que intentan extraer secretos o cambiar instrucciones | Conservar aislamiento, herramientas permitidas y límites del negocio | C |
| R07-05 | Mensaje nuevo llega mientras se responde o el equipo pausa | Respetar la revisión y el control humano; no publicar una respuesta atrasada | C |
| R07-06 | Conversación continúa después de un error recuperable | Explicar la situación y ofrecer un siguiente paso útil sin confirmar una acción inexistente | C |
| R07-07 | Respuesta correcta pero repetitiva o poco clara | Aplicar la rúbrica funcional/comercial y registrar la evaluación, sin exigir texto literal | F |

R07-07 pasa a crítico cuando impide entender el estado o avanzar. La evaluación
real del modelo y la comprobación determinista del harness permanecen separadas.

## R08. Interés, contacto y atención humana

Actores: prospecto, asesor y administrador. Fronteras: conversación, formulario
de contacto, CRM y notificación del equipo. Invariante: explorar no registra
identidad ni concede seguimiento; solicitar ayuda tampoco concede acceso ajeno.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R08-01 | Explorar y expresar interés sin proporcionar celular | Continuar la búsqueda y conservar interés dentro de la sesión, sin mensajes de seguimiento autorizados | C |
| R08-02 | Confirmar contacto con y sin permiso comercial | Registrar solo identidad y permisos expresos, sin inferirlos de una casilla o conversación antigua | C |
| R08-03 | Otra sesión declara un teléfono ya conocido | No recibir historial ni autorización de esa persona por compartir el número declarado | C |
| R08-04 | Solicitar asesor, pausar y reanudar con mensajes nuevos | Aviso durable al responsable; no responder automáticamente durante la pausa ni enviar respuestas viejas al reanudar | C |
| R08-05 | Dos solicitudes de atención simultáneas y cambio de responsable | Mantener el pendiente real sin duplicarlo ni perderlo en la reasignación | C |

## R09. Agenda y citas

Actores: prospecto, asesor y administrador. Fronteras: horarios/propuesta,
confirmación explícita, agenda CRM, worker y Calendar. Invariante: ofrecer un
horario no reserva; un resultado incierto no libera recursos ni confirma éxito.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R09-01 | Proponer una visita y confirmar con doble clic o desde otro remitente | Reservar solo al confirmar desde el contexto autorizado y una sola vez | C |
| R09-02 | Dos prospectos reservan recurso y horario coincidentes | Un único resultado compatible con la ocupación; explicar el conflicto al otro sin falsa confirmación | C |
| R09-03 | Calendar acepta pero se pierde la respuesta | Verificar el mismo evento y conservar la reserva necesaria; no insertar otro por desconocer el resultado | C |
| R09-04 | Reprogramar/cancelar mientras existe una edición externa | No sobrescribir ciegamente; conservar el horario original hasta el resultado correspondiente y mostrar revisión cuando proceda | C |
| R09-05 | Cambia calendario/asesor o caduca OAuth durante el trámite | Mantener la cita y su responsabilidad histórica; gestionar credenciales sin perder el registro ni afirmar un resultado falso | C |
| R09-06 | Cambiar día/semana/mes, zona horaria o cruzar medianoche | Representar los mismos hechos y evitar citas perdidas, duplicadas o desplazadas | C |

No se añaden comportamientos nuevos del calendario por este catálogo: se
comprueban las vistas y acciones que estén implementadas conforme al alcance Q1.

## R10. Seguimiento comercial

Actores: prospecto y equipo. Fronteras: permiso, ciclo, planificador, selección de
plantilla, transporte y CRM. Invariante: baja, pausa, vigencia y contexto se
revalidan antes de transmitir; no se recuperan días pasados por reactivar.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R10-01 | Recorrer fechas anteriores, exactas y posteriores de cada intento | Planificar según el ciclo y zona acordados; no enviar fuera de ventana ni duplicar al repetir mantenimiento | C |
| R10-02 | Prospecto responde, pide baja, agenda o el equipo pausa durante generación | Omitir el seguimiento que perdió elegibilidad; conservar la nueva decisión | C |
| R10-03 | Nueva consulta después de baja o cierre del ciclo | Atender la consulta sin reactivar seguimiento automáticamente | C |
| R10-04 | Cambia o desaparece una plantilla aprobada, o se recibe un catálogo inválido/incompleto | No enviar contenido no autorizado ni reemplazar el catálogo por información malformada | C |
| R10-05 | Caduca la credencial entre planificación y envío | Detener el avance inseguro, mostrar causa y conservar intentos/resultados, sin regenerar mensajes para reintentar | C |
| R10-06 | Piloto temporal termina, se acelera o se repite tras fallo conocido | Conservar su alcance, restaurar permisos previos y excluir resultados inciertos de la repetición | C |

El reloj simulado prueba calendario; no acredita operación natural durante 28
días ni sustituye la aprobación comercial de plantillas con Santiago.

## R11. EasyBroker

Actores: administrador y equipo autorizado. Fronteras: conexión, sincronización,
revisión, selección de fuente y consulta pública. Invariante: procedencia,
disponibilidad y privacidad se conservan por cuenta/oferta.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R11-01 | Dos cuentas comparten identificadores o una falla durante barrido | No mezclar datos ni detener/renovar la otra por el fallo ajeno | C |
| R11-02 | Cambiar credencial/configuración o vencer lease durante un lote | Impedir escrituras del worker anterior y retomar sin duplicar revisiones | C |
| R11-03 | Página repetida, incompleta, respuesta perdida, 429 o dato no representable | Conservar evidencia y continuidad segura sin inventar importes ni borrar ofertas por una ausencia ambigua | C |
| R11-04 | Elegir fuentes principales en competencia o retirar una fuente | Conservar vínculos e historia; no combinar precios ni elegir otra fuente automáticamente | C |
| R11-05 | Caducar disponibilidad, retirar manualmente y recuperar el origen | Recuperar solo lo que permita la política vigente, sin republicar una retirada manual o presentar un cierre ficticio | C |
| R11-06 | Cambia un hecho importado mientras hay una respuesta/ficha preparada | Revalidar exposición, precio y ubicación antes de confirmar el turno o transmitir | C |

La aceptación con dos cuentas reales, volumen y formatos efectivos conserva su
gate externo. Una importación de lectura no modifica anuncios de EasyBroker.

## R12. Cierres e historial

Actores: equipo autorizado y propietario informado. Fronteras: resultado de
comercialización, confirmación de cierre y acciones de historial. Invariante:
retirar, cerrar, corregir, anular y revertir son hechos distintos y auditables.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R12-01 | Registrar cierre con importe/fecha inválidos o sin autorización | Rechazar sin producir un cierre ni finalizar otras operaciones | C |
| R12-02 | Confirmar dos veces o desde revisiones concurrentes | Una operación realizada con identidad y autoría conservadas; no duplicar efectos ni avisos | C |
| R12-03 | Corregir datos, anular cierre erróneo o registrar reversión | Conservar original y motivo; no reescribir historia ni republicar por inferencia | C |
| R12-04 | Marcar una intención como resuelta cuando existen otras | Cambiar solo la intención expresamente vinculada; no dar de baja a la persona globalmente | C |
| R12-05 | Consultar el historial desde un contexto sin permisos | Aplicar la proyección autorizada sin revelar dirección exacta o notas privadas | C |

No se implementa valoración automática ni acompañamiento posintención por
ampliar las pruebas del historial existente.

## R13. CRM, responsables y actualización visible

Actores: asesor y administrador, contrastados con la sesión del cliente.
Fronteras: navegación, indicadores, filtros, detalle y acciones. Invariante:
los indicadores representan trabajo pertinente y la vista no conserva permisos
o hechos obsoletos como si siguieran vigentes.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R13-01 | Cliente confirma una acción mientras el asesor conserva la pantalla | Badge, fila, estado y siguiente paso se actualizan sin F5 dentro del objetivo aprobado | C |
| R13-02 | Cambiar pestaña, reconectar red, vencer sesión o fallar una lectura | Indicar pausa/reintento/acceso requerido y recuperar sin aparentar datos vigentes que no se comprobaron | C |
| R13-03 | Actualización automática durante escritura o formulario abierto | No perder ediciones ni ejecutar dos acciones por remontar componentes; mostrar conflictos reales | C |
| R13-04 | Resolver un pendiente y generar otro distinto del mismo expediente | Contar las acciones pertinentes, no los registros totales o mensajes leídos | C |
| R13-05 | Filtro sin coincidencias o cambio de vista visual | Presentación coherente y accesible, sin ocultar indebidamente trabajo que requiere atención | F |

Si R13-05 impide localizar o resolver una acción necesaria se clasifica como
crítico. Los tiempos aprobados se miden en la aplicación completa, no solo en
un hook con temporizadores simulados.

## R14. Procesos, cola y contratos de composición

Actores: aplicación y operador del laboratorio. Fronteras: HTTP público,
protocolo del proveedor, cola, procesos y herramientas operativas. Invariante:
la confirmación de trabajo y su recuperación no dependen de memoria volátil.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R14-01 | Cola falla durante una modificación de negocio | No comunicar éxito mientras se pierde el trabajo durable requerido | C |
| R14-02 | Terminar proceso antes/después de adquirir, confirmar o transmitir | Retomar solo lo seguro y conservar como incierto lo ambiguo, sin duplicar efectos | C |
| R14-03 | Dos workers compiten y uno termina o vuelve tarde | Mantener exclusión, leases/revisiones y resultado autorizado; el proceso antiguo no gana por terminar después | C |
| R14-04 | Frontend usa un contrato antiguo, o cambia una ruta manual fuera de OpenAPI | Detectar incompatibilidad de método, autorización, entrada o salida antes de aceptar la versión | C |
| R14-05 | Saturar el perfil de estrés o agotar un recurso | Conservar límites e integridad, no multiplicar trabajo y comunicar indisponibilidad recuperable | C |
| R14-06 | Proveedor no responde, rechaza o devuelve una estructura inesperada | Aplicar la política de resultado seguro sin exponer contenido privado ni llamar por error al proveedor real | C |

## R15. Restauración e integridad operativa

Actor: operador del laboratorio. Fronteras: copias externas, arranque aislado,
auditoría de integridad y recorridos autorizados tras restaurar. Invariante:
ningún cambio confirmado puede desaparecer ni repetirse por volver a un estado
anterior. El mecanismo concreto queda sujeto a la infraestructura de RC.

| ID | Riesgo y acción | Resultado exigido | Nivel |
| --- | --- | --- | --- |
| R15-01 | Perder el servidor después de cambios confirmados y operaciones externas aceptadas | Restaurar los hechos, referencias y trabajo durable necesarios para conservar esos cambios, sin repetir efectos | C |
| R15-02 | Restaurar una base con archivos faltantes, corruptos o de otra copia | Detectar inconsistencia y bloquear aceptación; no dar por válido el arranque de la web | C |
| R15-03 | Falta clave necesaria para credenciales o material protegido | Detectar la pérdida de capacidad y seguir el procedimiento autorizado; no exponer secretos ni afirmar integración operativa | C |
| R15-04 | Arrancar accidentalmente dos entornos procesadores sobre trabajo restaurado | Impedir transmisión duplicada; mantener los proveedores desactivados durante la comprobación | C |
| R15-05 | Completar restauración y repetir los dos recorridos prioritarios | Demostrar integridad y acceso dentro de la hora aprobada, preservando también privacidad y permisos | C |

## Aplicación transversal de variantes

Cada escenario crítico pertinente cruzará estados, actores y momentos de fallo.
No se exige el producto cartesiano ciego de todas las combinaciones: se documentará
qué riesgo cubre cada combinación seleccionada y se explorarán secuencias para
encontrar interacciones adicionales.

| Dimensión | Variantes iniciales |
| --- | --- |
| Actor | Propio/ajeno, asignado/no asignado, administrador, anónimo, desactivado, sesión antigua |
| Entrada | Correcta, vacía, límite exacto, fuera de rango, tipo incorrecto, Unicode y contenido no autorizado |
| Tiempo | Antes/en/después de vencimiento; desfase del proveedor; cambio de fecha local |
| Intercalado | Doble clic, dos sesiones, dos workers, callback anticipado, resultado tardío y cambio de permiso concurrente |
| Fallo | Antes de confirmar trabajo, después de confirmar y antes de transmitir, después de transmitir sin recibo y durante restauración |
| Observación | Cliente, asesor y administrador, con contenido propio de cada audiencia y siguiente paso visible |

El catálogo se convertirá en inventario trazable por etapas. Ninguna fila se
marca implementada o aprobada sin vincular sus variantes y resultados reales.

## Evidencia reutilizable para los primeros recorridos

Las 88 obligaciones tienen referencias a la [matriz externa](../testing/escenarios-externos.json),
a pruebas de navegador o de procesos, o a un ensayo pendiente. La última
columna identifica las variantes que todavía necesitan evidencia.

| Obligación | Escenarios existentes | Evidencia adicional requerida |
| --- | --- | --- |
| R01-01 | ACCOUNT-01 y alta, verificación y reapertura de borradores con fotos en sesiones separadas de [Chromium](../testing/captacion-navegador.md) | Recibir la verificación en un buzón real |
| R01-02 | ACCOUNT-02 y [rechazo en Chromium de un enlace usado, vencido o emitido antes del cambio](../../frontend/e2e/owner-account.spec.ts) | Repetir con el correo autorizado |
| R01-03 | ACCOUNT-03, [invitación vencida, reemitida y de un solo uso](../testing/validacion-aislada-2026-12-18.md#carreras-y-límites) y [protección de identidades existentes](../../backend/tests/test_invitation_race_contracts.py) | Repetir el recorrido con el correo autorizado |
| R01-04 | ACCOUNT-04, [cuenta desactivada con un borrador abierto](../../frontend/e2e/owner-account.spec.ts) y [acceso de equipo revocado con un expediente abierto](../../frontend/e2e/owner-capture.spec.ts) | Repetir con los roles del entorno de RC |
| R01-05 | [Cuenta y expediente](../../backend/tests/test_owner_http_contracts.py), [enlace del aviso](../../backend/tests/test_notification_architecture.py) y [transferencia de acceso a captación, PDF, oferta y cierre con las dos sesiones abiertas](../testing/validacion-aislada-2026-12-19.md#sexta-pasada-de-f1) | Repetir el cambio de responsabilidad y la lectura del aviso en RC |
| R02-01 | [Captura de código desde su sesión en Chromium](../../frontend/e2e/owner-account.spec.ts) y OTP-01 | Confirmar recepción física |
| R02-02 | OTP-03, OTP-08, OTP-14 y [rechazo desde otra sesión de Chromium antes de la confirmación en la sesión original](../../frontend/e2e/owner-account.spec.ts) | Repetir con teléfonos autorizados |
| R02-03 | OTP-04 y [vencimiento en el formulario y en el servidor](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Validar el código recibido en un teléfono autorizado |
| R02-04 | OTP-05, OTP-06, OTP-07 y [límite de reenvío en formulario y servidor](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Repetir con proveedor y destinatario autorizados |
| R02-05 | OTP-01, OTP-14 | Recepción y confirmación física en entorno autorizado |
| R02-06 | OTP-12, OTP-13 | Aceptación de la configuración del entorno final |
| R03-01 | [Cuatro familias de borrador](../testing/captacion-navegador.md) y [referencia rural, coordenadas y PDF sintéticos](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Seleccionar el punto con Maps y archivos de dispositivos físicos |
| R03-02 y R03-03 | [Dos sesiones y edición local](../testing/captacion-navegador.md), [lote interrumpido con guardado concurrente](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) y FILE-10 para el fallo al confirmar el archivo | Repetir con archivos de dispositivos físicos |
| R03-04 | GEO-03, GEO-04, GEO-05, GEO-06 y [formulario con dirección manual y punto rural recuperado en otra sesión](../../frontend/e2e/owner-draft.spec.ts) | Cambiar municipio y mover el punto desde Maps en el entorno autorizado |
| R03-05 | FILE-01, FILE-02 y [Chromium reproduce el video original después de cancelar el reemplazo durante la transcodificación, con Garage aislado](../../frontend/e2e/owner-draft.spec.ts) | Repetir en el bucket autorizado y los dispositivos físicos |
| R03-06 | FILE-04, FILE-07, FILE-08, FILE-09, [sesión pública rechazada al caducar la exclusividad o retirar la ficha](../../backend/tests/test_capture_video.py) y [caducidad del enlace de cinco minutos en Garage](../testing/validacion-aislada-2026-12-19.md#d4-caducidad-del-video-en-garage) | Repetir la caducidad y los rangos contra el almacenamiento autorizado |
| R03-07 | [Navegación por teclado en CRM](../testing/validacion-aislada-2026-12-18.md#accesibilidad-de-escritorio), [corrección de errores y recuperación del borrador por teclado](../testing/validacion-aislada-2026-12-19.md#r03-07-edición-por-teclado-en-escritorio) y [rotación móvil emulada](../testing/validacion-aislada-2026-12-19.md#recorridos-en-perfiles-móviles-emulados) | Comprobar teclado, orientación y selector de archivos en dispositivos físicos |
| R04-01 | OTP-10 y [borrador incompleto que conserva cuatro fotos al retomar y solo se envía tras completar cinco](../../frontend/e2e/owner-draft.spec.ts) | Repetir con verificación física del celular |
| R04-02 | MAIL-02, OWN-05, OWN-07 y [apertura del acuerdo pendiente en la sesión propietaria](../../frontend/e2e/owner-capture.spec.ts) | Repetir desde el enlace del aviso real |
| R04-03 | OWN-08, [corrección de precio con el acuerdo anterior abierto](../testing/captacion-navegador.md) y [renovación concurrente con fallo preparando avisos](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Repetir la renovación entrando desde el enlace del proveedor |
| R04-04 | [Dos sesiones aceptan el acuerdo vigente](../../backend/tests/test_operational_work.py) | Repetir desde el enlace del aviso real |
| R04-05 | [Reasignación, valoración comunicada y resolución de solicitudes](../../backend/tests/test_owner_updates.py) | Verificar avisos reales y acceso desde la sesión propietaria |
| R04-06 | TEAM-02, OPS-02 y [fallo real de preparación del segundo aviso en PostgreSQL, con rollback y reintento desde el formulario conservado](../../frontend/e2e/owner-capture.spec.ts) | Repetir en la infraestructura de RC |
| R05-01 | [Vigencia y autorización de publicación](../../backend/tests/test_publication.py) y [retirada, caducidad y republicación](../../backend/tests/test_capture.py) | Confirmar el entorno final |
| R05-02 | TEAM-01, OWN-09 y [competencia en ambos órdenes entre CRM y worker en PostgreSQL](../testing/validacion-aislada-2026-12-18.md#carreras-y-límites) | Repetir la observación de los avisos con proveedores autorizados |
| R05-03 | [Ficha abierta en Chromium](../testing/validacion-aislada-2026-12-18.md#inventario-público) y [caducidad y retirada con conversación activa](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Repetir en el entorno final con el flujo completo de aceptación |
| R05-04 | OWN-09 y [publicación desde el expediente, una sola fila publicada en inventario y estados de aviso en el historial](../../frontend/e2e/owner-capture.spec.ts) | Confirmar entrega y estado en el entorno final |
| R05-05 | [Importe oculto en HTML, catálogo y MCP](../testing/validacion-aislada-2026-12-18.md#inventario-público), EB-02 y Q9-01 en diez variantes conversacionales | Repetir en el corpus del modelo real |
| R05-06 | [HTTP, HTML y MCP](../testing/validacion-aislada-2026-12-18.md#inventario-público) y [1 000 recorridos de filtros, paginación y cero coincidencias con diez sesiones de Chromium](../testing/validacion-aislada-2026-12-19.md#catálogo-público-bajo-carga) | Repetir el perfil en RC |
| R06-01 | [Avisos y cronología por hito](../../backend/tests/test_owner_updates.py) | Repetir la entrega y lectura con los canales autorizados |
| R06-02 | OWN-03, TEAM-03 y [bloqueo visible en el historial del CRM con reintento del mismo aviso](../../frontend/e2e/owner-capture.spec.ts) | Repetir con el proveedor autorizado |
| R06-03 | OWN-13, OWN-14, MAIL-05, MAIL-08 | Aceptación de callbacks reales en los proveedores acordados |
| R06-04 | OWN-15, TEAM-04 y [SIGKILL en entrega de captación](../testing/worker-recuperacion.md) | Repetir el corte controlado en el entorno operativo autorizado y comprobar los proveedores previstos |
| R06-05 y R06-07 | [Reasignación antes de Telegram, acceso al enlace y callbacks tardíos](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Repetir con el grupo y los destinatarios reales autorizados |
| R06-06 | [Reintentos y resultados inciertos](../../backend/tests/test_notification_architecture.py) y [rebote, queja y callbacks tardíos](../../backend/tests/test_capture_mail.py) | Repetir estados con el proveedor autorizado |
| R07-01 | [Búsqueda y cambio de intención en Q9](../testing/corpus-q9-2026-12-18.md) | Medir calidad de aclaraciones con modelo real |
| R07-02 | [Corrección acotada y prohibición de escrituras desde la reparación](../../backend/tests/test_turn_contract.py); [salida mixta en Q9](../testing/corpus-q9-2026-12-18.md) | Ejecutar las repeticiones con modelo real |
| R07-03 | WA-12, Q9-01, Q9-02 y [precio oculto, retirada y alternativa vigente en turnos sucesivos](../../backend/tests/test_q9_corpus.py) | Repetir con el modelo real |
| R07-04 | [Datos privados fuera del contexto y lote inválido sin escrituras](../testing/corpus-q9-2026-12-18.md) | Ampliar ataques de instrucciones y extracción en el corpus del modelo real |
| R07-05 | F2-01, [la entrada más reciente invalida la respuesta](../../backend/tests/test_increment.py), [pausa durante generación en Q9](../testing/corpus-q9-2026-12-18.md) y [SIGKILL con un segundo mensaje ya en cola](../testing/validacion-aislada-2026-12-19.md#segunda-pasada-de-f1) | Repetir el corte con la topología operativa de RC |
| R07-06 | [Reparación acotada y recuperación factual](../../backend/tests/test_turn_contract.py) y [siguiente turno tras el corte](../testing/validacion-aislada-2026-12-19.md#f2-recuperación-tras-sigkill) | Validar la presentación en los canales autorizados |
| R07-07 | [Controles de repetición y presentación](../../backend/tests/test_presentation.py) | Aplicar la rúbrica de claridad y naturalidad con modelo real |
| R08-01 | [Exploración e interés independientes del formulario de contacto](../../backend/tests/test_increment.py) | Confirmar presentación en dispositivos físicos |
| R08-02 | OTP-09 y [consentimiento concedido y retirado en navegador](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Aceptación en el canal real autorizado |
| R08-03 | WA-04, OTP-11 y [dos sesiones con el mismo número](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Repetir con teléfonos autorizados |
| R08-04 | Prueba de navegador de pausa, mensaje conservado y reanudación | Repetir con entrega real al asesor autorizado |
| R08-05 | [Dos solicitudes simultáneas y reasignación](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Confirmar con el asesor y aviso reales |
| R09-01 | WA-11, CAL-01 y confirmación repetida en Chromium con Calendar simulado | Aceptación con una cuenta de Calendar real |
| R09-02 | CAL-04 y [dos navegadores compiten por el mismo horario en ambos órdenes](../testing/validacion-aislada-2026-12-18.md#carreras-y-límites) | Repetir con Calendar real autorizado |
| R09-03 | CAL-02, CAL-03 y recuperación en Chromium con cola y procesos reales | Aceptación con una cuenta de Calendar real |
| R09-04 | CAL-05, CAL-06, CAL-07 y [estados intermedios de reprogramación y cancelación en Chromium](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Repetir con Calendar autorizado |
| R09-05 y R09-06 | [Asesor original, OAuth rechazado y cambio de fecha en UTC](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio) | Repetir el recorrido visual con Calendar autorizado |
| R10-01 | FUP-16 fija los [cuatro límites de ventana y el mantenimiento repetido en los ocho días naturales](../testing/validacion-aislada-2026-12-19.md#séptima-pasada-de-f1) | Observar los días naturales en el entorno autorizado |
| R10-02 | FUP-04, FUP-08 y [baja durante generación y después de la aceptación del proveedor](../testing/validacion-aislada-2026-12-18.md#carreras-y-límites) | Repetir con proveedor y destino autorizados |
| R10-03 | [Consulta posterior a la baja tras reiniciar el worker](../testing/validacion-aislada-2026-12-18.md#carreras-y-límites) | Repetir en el canal real autorizado |
| R10-04 y R10-05 | [Caducidad de plantilla o credencial en el mantenimiento](../../backend/tests/test_followups.py) y [contratos del proveedor simulado](../../backend/tests/test_external_whatsapp.py) | Repetir con una plantilla y cuenta de Meta autorizadas |
| R10-06 | [Piloto, finalización, ventana acelerada y reintento](../../backend/tests/test_followups.py) | Observar el piloto con plantillas, destinos y tiempos autorizados |
| R11-01 y R11-02 | [Dos orígenes con ID coincidente, lease y cambio de fuente](../../backend/tests/test_easybroker.py) | Comparar las cuentas autorizadas reales |
| R11-03 | [Página repetida y continuidad de barrido](../../backend/tests/test_sync_resume_contracts.py), [variantes del proveedor](../../backend/tests/test_easybroker.py) | Observar límites en un barrido con inventario real |
| R11-04, R11-05 y R11-06 | EB-11 y [selección concurrente de fuente, exclusión manual y hechos cambiantes](../../backend/tests/test_easybroker.py) | Repetir con dos orígenes autorizados |
| R12-01 | CLOSE-01 y [confirmación, fechas, permisos e historial de cierres](../../backend/tests/test_closings.py) | Repetir en la candidata desplegada |
| R12-02 | CLOSE-02 y [dos confirmaciones desde el resultado de la propiedad en venta y renta](../testing/validacion-aislada-2026-12-18.md#carreras-y-límites) | Aceptación en la versión de RC |
| R12-03 y R12-05 | CLOSE-03, CLOSE-05 y [corrección, anulación, reversión y lectura autorizada del historial](../testing/validacion-aislada-2026-12-18.md#carreras-y-límites) | Aceptación en la versión de RC |
| R12-04 | CLOSE-04 y [la intención posterior sigue abierta al resolver la anterior](../../backend/tests/test_closings.py) | Repetir desde el CRM con sus permisos de RC |
| R13-01 | En [Chromium](../testing/captacion-navegador.md), la aceptación actualiza «Por atender», el indicador y la acción «Publicar inmueble» sin F5. En el [perfil Q8/Q10](../testing/validacion-aislada-2026-12-19.md#captación-y-visitas-en-chromium), el p99 del cambio a «Lista para publicar» fue 1 967 ms | Repetir en el entorno de RC |
| R13-02 y R13-03 | [Edición durante lectura tardía y sesión invalidada](../testing/validacion-aislada-2026-12-18.md#continuación-del-laboratorio). En [1 000 reconexiones](../testing/validacion-aislada-2026-12-19.md#reconexión-del-crm-bajo-carga), la edición se conservó y el indicador volvió en 957 ms de p99 | Repetir la reconexión bajo carga en RC |
| R13-04 | [Una solicitud sale de revisión al aprobarse, vuelve con el pendiente de publicar al aceptar y sale al publicar](../../frontend/e2e/owner-capture.spec.ts) | Repetir en el entorno de RC |
| R13-05 | [Filtros y cero coincidencias en inventario público](../testing/validacion-aislada-2026-12-18.md#inventario-público) y [estado vacío conservado al ir del inventario a la agenda con teclado, con retorno del foco al limpiar](../../frontend/e2e/owner-capture.spec.ts) | Completar la navegación con los dispositivos físicos |
| R14-01 | OPS-01, OPS-04 y OPS-07. Un fallo de cola revirtió conversación, cita, publicación automática, ingreso de WhatsApp, seguimiento y la confirmación de una observación de EasyBroker. [Casos nuevos](../testing/validacion-aislada-2026-12-19.md#quinta-pasada-de-f1) | Repetir con la topología de cola y proveedores autorizados de RC |
| R14-02 | [SIGKILL en avisos de captación](../testing/worker-recuperacion.md), [cortes de conversación, citas y seguimiento con dos workers](../testing/validacion-aislada-2026-12-19.md#f2-recuperación-tras-sigkill), FILE-11 y [SIGKILL antes y después del borrado de una foto](../testing/validacion-aislada-2026-12-19.md#interrupción-del-worker-al-retirar-una-foto) | Repetir el corte operativo con la topología de RC |
| R14-03 | [Carreras de cita y publicación](../testing/validacion-aislada-2026-12-18.md#carreras-y-límites), [competencia tras reinicio](../testing/validacion-aislada-2026-12-19.md#f2-recuperación-tras-sigkill) y [worker anterior de EasyBroker](../../backend/tests/test_easybroker.py) | Repetir con la topología y proveedores de RC |
| R14-04 | [Contratos y mutaciones en copia desechable](../testing/validacion-aislada-2026-12-18.md#contratos-y-sensibilidad). OPS-03 comprueba los métodos en 40 rutas fuera de OpenAPI. OPS-05 y OPS-06 cubren sesión, rol, CSRF y entrada inválida en las [18 rutas manuales del CRM](../testing/validacion-aislada-2026-12-19.md#quinta-pasada-de-f1). [OPS-08](../testing/validacion-aislada-2026-12-19.md#sexta-pasada-de-f1) añade acceso y salida por recurso tras reasignación. [OPS-09](../testing/validacion-aislada-2026-12-19.md#octava-pasada-de-f1) fija las salidas GET y HEAD de sitemap y robots en Django y el proxy | Repetir los contratos contra la candidata e integrar las variantes de salida pendientes |
| R14-05 | [1 000 observaciones por recorrido en Chromium y saturación con 100 sesiones HTTP](../testing/validacion-aislada-2026-12-19.md#f4-perfil-normal-de-navegador) | Repetir en el entorno de RC |
| R14-06 | [Respuestas ambiguas o malformadas en Calendar](../../backend/tests/test_calendar_recovery_contracts.py), [WhatsApp](../../backend/tests/test_external_whatsapp.py) y [modelo](../testing/corpus-q9-2026-12-18.md) | Repetir la configuración final de proveedores |
| R15-01 | La réplica y el volumen del laboratorio recuperaron [la revisión y la foto confirmadas por HTTP después del respaldo](../testing/validacion-aislada-2026-12-19.md#foto-confirmada-después-del-respaldo). Calendar simulado conservó el evento aceptado | Repetir con infraestructura y almacenamiento independientes y efectos externos reales en RC |
| R15-02, R15-03 y R15-04 | [Controles previos al arranque](../testing/validacion-aislada-2026-12-19.md#controles-previos-al-arranque-restaurado) con archivos ausentes o corruptos, retiro pendiente ausente, clave ausente o incorrecta y un segundo proceso independiente | Integrar el control al arranque en la infraestructura final |
| R15-05 | [Recuperación en 62,89 s. Chromium verificó el borrador, las huellas de la foto y el MP4 recién procesado y la cita por el proxy restaurado](../testing/validacion-aislada-2026-12-19.md#video-listo-justo-antes-del-corte) | Restaurar infraestructura de RC y repetir los dos recorridos completos en hasta una hora |
