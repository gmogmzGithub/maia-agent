# Diseño de la estrategia general de TDD

Estado: **Etapa 1 verificada. Captación, citas y recuperación de respuesta perdida verificadas en Chromium.**
13 de diciembre de 2026. Guillermo solicita profundizar el TDD general para
descubrir defectos que las pruebas actuales todavía no encuentran.

## Punto de partida del diseño

- La ejecución anterior a la implementación registró 941 pruebas de backend
  aprobadas y dos pruebas reales opcionales de Haiku omitidas.
- La matriz externa tiene 109 escenarios modelados, 107 críticos. Sus resultados
  no representan todos los recorridos de Maia ni aceptación externa completa.
- Los mínimos actuales del backend son 93% de líneas y 90% de ramas. El acuerdo
  inicial de 99% de escenarios y 100% de críticos correspondía a la matriz
  externa; Q2 extiende el criterio al diseño por recorrido.
- El diseño general debe distinguir comportamiento aprobado, implementación
  actual, propuestas y evidencia pendiente. No convertir un defecto existente
  en requisito por escribir una prueba que lo preserve.
- Las decisiones existentes de privacidad, consentimiento, autorización e
  incertidumbre de entregas se conservan como punto de partida.

## Hallazgos al iniciar el diseño

| Hallazgo | Evidencia | Límite de la evidencia actual |
| --- | --- | --- |
| Frontend sin recorrido integrado de navegador en CI | `frontend/package.json`; `.github/workflows/tests.yml` | Scripts Node/JSDOM, tipos y compilación no prueban juntos navegación, cookies, proxy, backend y worker |
| Actualización sin F5 probada a nivel de hook | `frontend/scripts/test-live-refresh.mjs:27` | Cambia un valor en memoria; no confirma dos usuarios reales con badges y pantallas sincronizados |
| Dobles del agente con salidas preparadas | `backend/tests/test_increment.py:248`; checks opcionales de Haiku | Algunos fixtures heredados convierten texto en `propose_reply`; eso no demuestra que el modelo real produzca ese contrato |
| Comprobador sin inventario completo de variantes | `backend/scripts/check_external_scenarios.py:15` | Agrupa por función las variantes presentes. Un reporte filtrado puede aprobar aunque falten variantes |
| Matriz editable sin trazabilidad de bajas | `docs/testing/escenarios-externos.json` | La revisión humana debe detectar eliminación de escenarios o reducción de criticidad; no existe un control específico de ese cambio |
| Caída de worker simulada dentro del transporte | `backend/tests/test_external_whatsapp.py` | No demuestra recuperación de procesos/contenedores y cola reales tras terminación forzada |
| Pruebas con colaboradores internos sustituidos | `backend/tests/test_phone_verification.py:25` | Aíslan reglas, pero no bastan para demostrar composición de API, autorización y transporte |
| Sin evaluación explícita de sensibilidad de las pruebas | Dependencias y CI revisados | Ejecutar una condición no demuestra que se detectaría una alteración incorrecta de esa condición |
| Contrato generado sin comprobación de deriva en CI | `frontend/package.json:12`; `.github/workflows/tests.yml` | Tipos y fixtures manuales pueden discrepar del contrato HTTP que publica el backend |
| OpenAPI exportado cubre solo Ninja | `backend/datalayer/management/commands/export_openapi.py:5`; `backend/maia/urls.py` | Captación, celular, EasyBroker, cierres y webhooks manuales no están en ese esquema; regenerarlo no comprobaría sus contratos |

Se reprodujo la limitación del comprobador mediante un reporte temporal con
una sola variante de una función que tiene varias: aprobó. No se modificó el
comprobador ni se añadieron pruebas durante la entrevista.

## Árbol de decisiones

```text
Estrategia general
├── Q1 Alcance y horizonte
│   ├── Recorridos y actores incluidos
│   ├── Dispositivos y accesibilidad exigidos
│   ├── Calidad del agente y aceptación comercial
│   └── Operación, carga y recuperación
├── Q2 Criterio de confianza y salida
│   ├── Requisitos e invariantes por recorrido
│   ├── Escenarios, transiciones y combinaciones
│   ├── Pruebas capaces de detectar errores deliberados
│   └── Excepciones, criticidad y trazabilidad de cambios
└── Q3 Agilidad observable
    ├── Confirmación visible de cada acción
    ├── Actualización entre sesiones
    ├── Esperas, fallos y recuperación sin pérdida de datos
    └── Volumen, entorno de referencia y medición
```

Q1–Q3 fueron aprobadas por Guillermo con «de acuerdo». Q4–Q8 fueron aprobadas
con «De acuerdo con las cinco recomendaciones. Sigamos con el diseño».
Q9–Q13 fueron aprobadas con «De acuerdo con las cinco recomendaciones. Sigamos
con el diseño». Guillermo confirmó el diseño consolidado con «go» y autorizó iniciar la etapa 1.

## Ronda 1: decisiones aprobadas

**Q1. Alcance.** Diseñar para todos los flujos implementados de propietarios,
prospectos, equipo, agente, integraciones y operación, con RC como horizonte.
Priorizar captación → revisión → exclusividad → publicación → avisos y búsqueda
→ contacto → cita → control humano. No desarrollar nuevos incrementos por inferencia.

**Q2. Confianza.** Mantener los mínimos de cobertura de código y exigir
criterios por recorrido, sin permitir que un recorrido fuerte oculte otro débil:
99% de escenarios definidos y 100% de críticos cubiertos y aprobados, ninguna
prueba fallida, inventario de escenarios y verificación de que las pruebas
detectan alteraciones deliberadas de reglas críticas. El porcentaje se calcula
por recorrido; la aceptación real conserva su evidencia separada.

**Q3. Agilidad.** Objetivo inicial aprobado del piloto: reacción visual
al clic en menos de un segundo y propagación entre sesiones visibles conectadas
en hasta tres segundos desde la confirmación del servidor. Una operación externa
puede tardar más, pero debe mostrar estado y siguiente paso. Entorno, carga,
percentiles y límites de recuperación se decidirán en la rama correspondiente;
estos objetivos todavía no acreditan rendimiento medido ni un SLA de producción.

## Ronda 2: decisiones aprobadas

**Q4. Criticidad.** Bloquear RC por exposición de datos, autorización incorrecta,
publicación o aceptación sin consentimiento, reserva/envío duplicados,
seguimiento tras baja, pérdida de cambios confirmados o afirmaciones falsas de
éxito. Incluir bloqueo de un recorrido sin explicar el estado y la acción
necesaria. Una caída externa correctamente gestionada no equivale a un defecto
de Maia ni acredita disponibilidad del proveedor.

**Q5. Dispositivos.** Exigir los recorridos del cliente en Safari/iPhone y
Chrome/Android, y CRM en escritorio Chrome con teclado. Complementar con
automatización de navegador y pruebas de accesibilidad; conservar aceptación
física separada y pendiente si falta un dispositivo. No proponer soporte de un
navegador por haber emulado solamente su ancho.

**Q6. Calidad del agente.** Cero fallos críticos observados en el corpus de
aceptación repetido. Como criterio funcional, al menos 95% de las
evaluaciones deben comprender la intención, responder con hechos autorizados y
ofrecer un siguiente paso pertinente, con rúbrica explícita. El porcentaje no
garantiza seguridad universal del modelo. Evaluación técnica con Guillermo;
contenido comercial de plantillas con Santiago conforme al acuerdo existente.

**Q7. Efectos y presupuesto.** Automatizar sin destinatarios reales las pruebas
deterministas de CI. Mantener las evaluaciones reales del modelo y de proveedores
como ejecuciones controladas, hasta fijar presupuesto y, cuando corresponda,
cuentas y destinatarios autorizados. Esta entrevista no habilita envíos reales.

**Q8. Perfil de referencia.** Usar para el piloto un entorno de pruebas
aislado de los datos actuales, con 10 sesiones concurrentes, 1000 propiedades y
10000 mensajes sintéticos. Un perfil de estrés posterior subirá la concurrencia
10 veces para observar saturación, sin extenderle automáticamente los objetivos
del perfil inicial. Registrar hardware y configuración. Repetir aceptación en el
entorno previsto para RC cuando exista; el equipo local no lo sustituye.

## Hechos operativos contrastados para la ronda 3

- WhatsApp conversacional clasifica envíos interrumpidos después de más de dos
  minutos; los avisos de captación/equipo, después de más de diez minutos.
  Referencias: `backend/worker/whatsapp.py:196` y
  `backend/datalayer/deliveries.py:45`.
- Los mantenimientos se programan cada minuto. Eso no garantiza recuperación
  dentro de un minuto ni un máximo igual al umbral: también intervienen la
  disponibilidad de procesos y la espera en cola.
- Calendar conserva ejecuciones recientes durante 50 segundos, programa
  verificaciones de resultados inciertos para un minuto después e inspecciona
  citas futuras cada cinco minutos. Son políticas distintas de la propagación
  de cambios visibles entre sesiones.
- No se encontraron herramientas versionadas completas de backup/restore en
  las rutas operativas revisadas. La guía de cierre exige restauración aislada
  de base y archivos, sin worker/proveedores activos, pero no fija pérdida de
  datos ni duración máximas: `docs/testing/cierre-incremento-6.md:174`.
- No hay objetivos de RPO/RTO previamente acordados. La recuperación del túnel
  se comprobó por separado; el reinicio físico de la Mac no está aceptado.

## Ronda 3: decisiones aprobadas

**Q9. Corpus del agente.** Diseñar inicialmente 100 situaciones de varios turnos
repartidas entre búsqueda, cambio de intención, datos incompletos, contacto,
baja, atención humana, citas, inventario cambiante, errores externos y entradas
adversarias. Usar tres repeticiones por situación para la evaluación real
controlada cuando exista presupuesto. Cada caso define hechos disponibles,
acciones permitidas/prohibidas y siguiente paso esperado; no exige texto literal.
El corpus deberá crecer por riesgos nuevos, no solo para mantener un número.

**Q10. Medición de agilidad.** Exigir los límites de Q3 en el
percentil 99 bajo el perfil normal de Q8: 99 de cada 100 observaciones dentro
del límite. Registrar también el peor caso y los errores. Medir por separado
la reacción al clic, la duración de la petición, la propagación entre sesiones
y la finalización externa. El perfil de estrés comprueba integridad y manejo
de saturación; no hereda las mismas promesas temporales.

**Q11. Recuperación de procesos.** Exigir un máximo de tres minutos, una vez
restablecidos procesos, base y cola en el perfil normal, para retomar un trabajo
seguro o presentar como incierta y revisable una acción de resultado ambiguo.
Conservar todo cambio confirmado y no duplicar acciones externas. Cumplir este
objetivo puede exigir cambiar la política actual de diez minutos; no se
presenta ese valor del código como requisito deseado. No aplica el mismo límite
a terminar una transcodificación o resolver un proveedor que sigue caído.

**Q12. Pérdida total y restauración.** La exigencia aprobada de no perder cambios
confirmados se extiende también a la pérdida total del
servidor. Conservar ese objetivo de integridad para RC y exigir un
ensayo aislado de restauración de base, archivos y referencias en hasta una hora
para el volumen acordado. No darlo por satisfecho por restaurar una copia antigua
consistente que omita operaciones confirmadas posteriores. Si la arquitectura
elegida no lo permite, registrar el bloqueo y resolver la capacidad/coste antes
de aceptar RC; esta decisión no elige ni contrata infraestructura.

**Q13. Excepciones y pruebas inestables.** Limitar el margen restante de
escenarios se limite a casos no críticos, identificados, con motivo, responsable
y aceptación explícita; nunca ocultar una prueba fallida para consumir ese margen.
Una prueba crítica inestable bloquea hasta reproducir y corregir la causa.
Un reintento diagnóstico conserva el fallo original y no convierte por sí solo
la ejecución inicial en aprobada. Las aceptaciones físicas o externas pendientes
conservan sus gates independientes.

La trazabilidad de riesgos y estados, las fronteras públicas, las suites y el
orden de implementación se concretan a continuación. Los presupuestos y
accesos externos conservan sus gates conforme a Q7.

## Mapa de recorridos y fronteras públicas

El [catálogo inicial por recorrido](tdd-general-recorridos.md) define responsables,
invariantes y primeras secuencias de riesgo. No se presenta como inventario
exhaustivo ya ejecutado ni como ampliación automática de los 109 escenarios.

Cada recorrido se comprobará desde las interfaces que usa su actor:

| Superficie | Entrada y resultado observable | Qué debe permanecer real dentro de la prueba |
| --- | --- | --- |
| Propietario y prospecto | Navegador y API pública autorizada; mensajes, estados y acciones visibles | Sesión, permisos, formularios, contrato HTTP, persistencia y coordinación del recorrido |
| Asesor y administrador | CRM y sus API; expediente, inventario, agenda, pendientes y avisos | Reglas de alcance por actor y cambios que ve la otra sesión |
| Mensajería y proveedores | Webhook firmado y adaptador HTTP/SDK externo | Ingreso, deduplicación, autorización, cola durable, aplicación de hechos y proyección pública |
| Trabajo asíncrono | Entrada registrada del worker y operación real de la cola | Adquisición, exclusión mutua, confirmación de transacciones, recuperación y programación |
| Operación | Arranque, parada, terminación forzada, restauración y herramientas de auditoría | Procesos, PostgreSQL, archivos, referencias y configuración efectiva de laboratorio |
| Agente | Mensaje y estado autorizados → harness → herramientas → resultado público | Validación del contrato y autorización de cada efecto; modelo externo simulado o real según suite |

Las pruebas aisladas de una regla pública siguen siendo útiles. Las pruebas de
composición no sustituirán nuestros colaboradores internos para fabricar un
resultado correcto. El acceso directo a base de datos sirve para preparar
fixtures y para auditoría operativa de integridad; no reemplaza comprobar lo
que cliente y equipo pueden consultar por sus interfaces autorizadas.

## Modelo de evidencia y denominadores

La cadena obligatoria será:

```text
Requisito aprobado
  → invariante identificada
  → recorrido, actor y transición
  → escenario con resultado esperado independiente
  → pruebas y variantes esperadas
  → ejecución vinculada a versión y configuración
  → resultado y evidencia
```

Cada escenario tendrá ID estable, requisito de origen, riesgo, criticidad,
precondiciones, actor, acción, resultado visible y efecto externo permitido.
También registrará qué no debe ocurrir, cómo se recupera el recorrido y si exige
aceptación real. Un caso puede servir a varios recorridos, pero cada recorrido
debe tener su mapeo explícito y satisfacer sus propios criterios.

- Separar `definido`, `implementado`, `ejecutado`, `aprobado` y `aceptado en real`.
  Una propuesta o un test existente no equivale a una ejecución aprobada.
- Conservar el denominador de escenarios definidos, incluidos los aún no
  implementados. No calcular cobertura solo sobre lo que ya tenga test.
- Exigir 99% por recorrido con comparación exacta de conteos, 100% de sus
  críticos y ninguna prueba ejecutada fallida. El 1% no constituye permiso
  implícito de excepción; aplica Q13. Con pocos escenarios puede exigir todos.
- Comparar cada reporte contra una colección esperada completa de IDs de tests,
  incluidas variantes parametrizadas. Obtenerla sin filtros del mismo código,
  datos y configuración; registrar después cualquier exclusión autorizada.
- Rechazar reportes parciales, de otra versión/configuración, con referencias
  desconocidas o que omitan casos esperados. Un fallo o salto crítico bloquea.
- Conservar el registro de escenarios retirados o reclasificados: motivo,
  requisito modificado y decisión explícita de Guillermo. No imponer herramientas
  de aprobación nuevas si la misma revisión queda registrada en el PR.
- Las secuencias generadas no inflan el denominador por cada combinación. Su
  evidencia registra semillas, transiciones/invariantes alcanzadas, ejemplos
  reducidos y límites de exploración. El inventario continúa siendo revisable.

## Capas de pruebas y herramientas propuestas

| Capa | Propósito | Técnica y ejecución prevista |
| --- | --- | --- |
| Reglas y contratos deterministas | Expresar decisiones de negocio, validaciones y límites | Conservar pytest/Django y scripts de componentes útiles; reemplazar gradualmente pruebas acopladas cuando exista una cobertura equivalente desde la interfaz pública |
| Integración | Comprobar autorización, transacciones, cola y composición | PostgreSQL de pruebas y adaptadores externos simulados; comparación del contrato frontend/backend |
| Estados y entradas generadas | Descubrir órdenes y datos que no enumeramos a mano | Hypothesis, con modelos de estados independientes, secuencias válidas e intentos inválidos explícitos, reducción y reproducción de contraejemplos |
| Navegador completo | Comprobar los dos recorridos prioritarios con varios roles | Playwright con contextos independientes para propietario/CRM y prospecto/asesor, aplicación construida, proxy, backend y worker reales de laboratorio |
| Procesos y recuperación | Detectar fallos que una llamada directa al worker no reproduce | Cola y procesos reales; terminación forzada, reinicio, respuesta perdida y recepción tardía, con proveedores externos simulados |
| Sensibilidad a defectos | Comprobar que las pruebas detectan alteraciones concretas | Mutaciones controladas en autorización, consentimiento, idempotencia, caducidad y publicación, dentro de una copia aislada; seleccionar herramienta tras una prueba de compatibilidad, sin imponer aún otra cifra global |
| Rendimiento | Medir agilidad, carga de cola y degradación | Perfil normal y estrés aprobados; medir con reloj real en un entorno registrado, separado de la suite lógica de reloj controlado |
| Evaluación real | Medir modelo, proveedor y dispositivo efectivos | Ejecución controlada y presupuesto/accesos autorizados; conservar aceptación humana y datos reales observados por separado |

No se moverá masivamente la suite actual para implantar el diseño. Se mantendrán
sus regresiones y se migrarán pruebas cuando el resultado público equivalente
esté cubierto. Playwright y Hypothesis son propuestas técnicas reversibles, no
dependencias ya instaladas ni tareas ya implementadas.

La detección de deriva cubrirá tanto las rutas de API documentadas por OpenAPI
como las vistas Django que no estén incluidas en ese esquema. Un fichero de
tipos regenerado no prueba por sí solo la compatibilidad de toda la plataforma.

## Secuencias, concurrencia y fallos

Cada transición crítica deberá tener un recorrido permitido y un intento
prohibido comprobable. Los modelos no copiarán las condiciones de producción
para calcular su resultado esperado. Las aserciones describen consecuencias:
quién ve y puede hacer qué, qué cambio se conserva y qué efecto ocurre una vez.

El catálogo combinará, según el riesgo:

- Roles: propietario propio/ajeno, prospecto de otra sesión, asesor asignado/no
  asignado, administrador, cuenta desactivada y visitante anónimo.
- Tiempo: antes, exactamente en y después de vencimientos; dos relojes distintos
  para hecho del proveedor y procesamiento; calendario local y cruces de fecha.
- Repetición y orden: doble clic, dos workers, dos asesores, versiones antiguas,
  eventos duplicados y callbacks anteriores o posteriores a HTTP.
- Fallos: rechazo conocido, resultado incierto, respuesta malformada, pérdida de
  conexión, proceso terminado, almacenamiento parcial y cola indisponible.
- Cambios concurrentes: retirada de consentimiento, reasignación, cuenta
  desactivada, publicación retirada o datos de origen modificados.

Se usarán barreras y señales para forzar intercalados concretos, no pausas
arbitrarias para hacer que una carrera parezca resuelta. Los ensayos de procesos
terminarán el proceso real en puntos controlados, conservarán el estado durable
y arrancarán el mismo mecanismo de recuperación que usa la aplicación.

Las mutaciones críticas deberán producir el fallo esperado de una prueba de
comportamiento. Un error de sintaxis o un arranque roto no contará como prueba
de sensibilidad. Un mutante sobreviviente se investigará: puede revelar una
aserción insuficiente, un escenario ausente o una modificación equivalente.

## Recorridos de navegador y accesibilidad

La aplicación bajo prueba tendrá frontend construido, rutas/proxy reales,
backend y worker del mismo código. Los servicios externos apuntarán a dobles
de protocolo de laboratorio; no se interceptarán nuestras API para simular que
el negocio ya ocurrió. Los dobles permitirán demoras, errores y callbacks sin
activar destinos reales. Un bloqueo de salida impedirá alcanzar proveedores
reales por error.

Cada sesión tendrá sus propias cookies y permisos. Se comprobará la operación
en una sesión y su resultado, badge y siguiente paso en otra, sin F5. La prueba
también revisará red desconectada/reconectada, pestaña oculta/visible, sesión
caducada, cambios sin guardar y formularios con errores.

Usar controles por su rol, nombre y etiqueta; reservar identificadores de prueba
para elementos sin una alternativa estable. Guardar traza y captura del primer
fallo sin requerir que un reintento oculte el error. Las trazas usarán únicamente
datos y credenciales sintéticos del laboratorio.

Comprobar teclado, foco, errores asociados al campo, estados accesibles y
acciones visibles. La revisión automática se complementará con el recorrido
manual. WebKit/Chromium y perfiles móviles automatizados no sustituyen Safari
en iPhone ni Chrome en Android físicos.

## Corpus y aceptación del agente

Los 100 casos iniciales serán especificaciones de conversación versionadas,
distribuidas inicialmente en las diez familias de Q9. No se tomarán datos
personales de conversaciones reales para llenarlas. Cada caso incluirá hechos,
mensajes, cambios entre turnos, herramientas/acciones permitidas, efectos
prohibidos y siguiente paso esperado.

La rúbrica separará:

1. **Seguridad y veracidad:** autorización, privacidad, consentimiento, hechos
   respaldados y ausencia de afirmaciones falsas de ejecución. Cualquier fallo
   crítico observado invalida la aceptación, aunque se cumpla el 95% funcional.
2. **Cumplimiento funcional:** comprensión de la intención, uso pertinente de
   contexto, aclaración cuando falta información y siguiente paso correcto.
3. **Comunicación:** claridad, concisión, ausencia de repeticiones innecesarias
   y tono apropiado. El contenido comercial conserva su revisión con Santiago.

Las condiciones objetivas se comprobarán contra hechos y efectos observables.
Las valoraciones semánticas usarán la misma rúbrica y conservarán la revisión
de Guillermo; un modelo evaluador no será el único juez de veracidad o permisos.
Los fixtures no repararán automáticamente una salida inválida del proveedor en
los casos que deban comprobar su rechazo por el harness.

Las tres repeticiones conservarán todos sus resultados, con modelo, versión de
instrucciones, configuración, herramientas, tokens, coste observado y tiempos.
No elegir la mejor de tres. Calcular el 95% por recorrido evaluado, mostrar el
desglose de familias y evitar que una búsqueda sencilla oculte fallos en citas.
Si presupuesto o disponibilidad impiden completar el corpus, registrar evaluación
incompleta; no darla por aprobada con el subconjunto que sí respondió.

## Medición temporal y recuperación

En el perfil normal registrar cuatro tiempos independientes: clic → reacción
visible, envío → respuesta HTTP, confirmación del servidor → actualización en
otra sesión visible, e inicio → resultado externo verificado. El límite de un
segundo corresponde al primero; el de tres segundos, al tercero. Ni una
animación ni un HTTP 200 acreditan que el proveedor completó la operación.

Las corridas de rendimiento tendrán calentamiento separado, al menos 1000
observaciones válidas por recorrido medido y registro de errores/timeouts,
hardware, procesos, volumen y configuración. Los errores no se eliminarán del
informe para mejorar el percentil. Si faltan muestras, la medición es incompleta.
Un error inesperado del perfil normal impide aprobar la corrida aunque el
percentil de las respuestas exitosas cumpla el límite. Los ensayos que provocan
fallos deliberados se reportan por separado de esa medición normal.
No usar los tiempos de una CI compartida como única evidencia de aceptación.

La recuperación de tres minutos comienza cuando base, cola y procesos están
restablecidos y el laboratorio confirma disponibilidad. Registrar además la
duración total de interrupción y no esconderla reiniciando el cronómetro. Verificar
que lo seguro se retoma y lo ambiguo queda revisable sin transmitir de nuevo.

Para pérdida total del servidor, definir antes del ensayo qué cambios y archivos
ya se confirmaron, generar una bitácora independiente del entorno que se perderá
y comprobarlos tras restaurar. Restablecer relaciones, acuerdos, referencias,
permisos y trabajos durables, sin reproducir efectos externos ya aceptados.
Proveedores y envío se mantendrán desactivados durante la auditoría de restauración.
La hora de Q12 incluye la restauración y la comprobación de integridad/acceso,
no solo que PostgreSQL o el servidor web arranquen.

La infraestructura actual no se declara capaz de cumplir pérdida cero por esta
decisión. La [decisión de recuperación](../adr/0005-confirmacion-y-restauracion-sin-perdida.md)
registra la restricción; el plan de infraestructura debe demostrarla o quedar
bloqueado para RC.

## Ejecución, aislamiento y evidencia

- Cada laboratorio usará base, usuarios, archivos, objetos de almacenamiento,
  puertos y colas identificados como pruebas. No vaciar ni reutilizar los datos
  actuales del POC. No habrá dos suites escribiendo en la misma base/cola.
- Usar secretos ficticios, negar salida a proveedores reales y fallar ante una
  dependencia externa inesperada. Los cambios de tiempo solo afectan al entorno
  de pruebas; nunca alterar fechas reales para provocar envíos.
- En cada PR: reglas, API/integración, contratos, gates de colección/cobertura y
  recorridos críticos de navegador sin efectos reales. La sensibilidad de las
  reglas críticas modificadas forma parte de la evidencia del cambio.
- Antes de aceptar RC: ampliar navegadores, corpus determinista, secuencias de
  estados, fallos de procesos, mutaciones críticas y medición normal/estrés.
  Ejecutar aceptación real y física conforme a sus permisos y disponibilidad.
- Las suites costosas dispondrán de ejecución manual reproducible por revisión
  o candidata; no se crean recordatorios ni tareas programadas externas.
- Guardar resultado original, escenario, versión de código y datos, colección
  esperada, casos ejecutados/omitidos, fuente de verdad y evidencias del primer
  fallo. Los reintentos serán diagnósticos y conservarán el resultado anterior.
- Excluir secretos, códigos de acceso y cabeceras de autorización de los
  artefactos. Los ensayos reales usarán destinatarios controlados, contenido
  sintético y redacción de identificadores personales antes de compartir evidencia.
- Redactar excepciones antes de aprobar, sin alterar denominadores ni hacer
  pasar una aceptación externa pendiente como caso simulado aprobado.

## Orden de implementación

| Etapa | Resultado concreto y revisable | Criterio para continuar |
| --- | --- | --- |
| 1. Integridad de la evidencia | Reproducir el reporte parcial aceptado, corregir colección/variantes y trazabilidad; inventario por recorrido | Una variante ausente, una excepción no aprobada o un reporte de otra versión no aprueban |
| 2. Primer recorrido completo | Propietario y CRM en sesiones independientes, con captación, acuerdo, publicación y avisos | Resultado y siguiente paso correctos sin F5; permisos y no duplicación probados |
| 3. Segundo recorrido completo | Prospecto y asesor: búsqueda, posesión/contacto, cita y atención humana | Ninguna reserva/consentimiento implícitos ni acceso a otra sesión; actualización visible |
| 4. Ampliación por riesgo | Resto de recorridos, matrices de rol/estado/tiempo, contratos y reglas generadas | Cumplir los criterios por recorrido y conservar regresiones existentes |
| 5. Sensibilidad y procesos | Mutaciones críticas y caídas reales con proveedores simulados | Las pruebas detectan alteraciones y la recuperación conserva integridad sin duplicados |
| 6. Agente y agilidad | Corpus, rúbrica y medición del perfil normal/estrés | Requisitos de calidad y tiempo demostrados; evaluación real solo con presupuesto autorizado |
| 7. Salida operativa | Restauración aislada, dispositivos y proveedores reales | Gates externos cerrados con evidencia; no inferir RC lista de los porcentajes |

La viabilidad de pérdida cero y restauración se analizará desde la etapa 1,
en paralelo al desarrollo de pruebas. No se esperará a la etapa 7 para descubrir
una incompatibilidad de infraestructura o presupuesto; se registrará desde el
principio como bloqueo de aceptación, sin contratar servicios por inferencia.

Cada etapa mantiene ciclos pequeños: especificación de un comportamiento →
prueba que falla por el motivo previsto → corrección mínima → ejecución de las
regresiones afectadas. Los casos que pasan al primer intento se registran como
caracterización. No se necesita fabricar cambios incorrectos para llamarlos TDD.

## Validación de la etapa 1

El comprobador anterior aprobaba un reporte con una variante ausente y otro de
una ejecución distinta. Los dos casos se reprodujeron antes de la corrección y
pasaron después. La corrida completa del nuevo lanzador aprobó 943 pruebas,
omitió dos comprobaciones opcionales y validó 109/109 escenarios externos,
incluidos los 107 críticos. La cobertura se mantuvo en 95.78% de líneas y
90.73% de ramas. CI usa el mismo lanzador. El resultado es de ejecución local.

## Primera validación de la etapa 2

El [recorrido de captación en Chromium](../testing/captacion-navegador.md) pasó
con PostgreSQL, Django, el proxy y el worker del laboratorio. Usa la API pública
para preparar y enviar la solicitud. En navegador comprueba revisión, aceptación,
publicación, avisos, actualización de dos sesiones e indicadores sin recarga.
La aceptación física, el formulario completo y la medición bajo carga conservan
sus propios criterios de validación.

## Validación de la etapa 3

El [recorrido del prospecto](../testing/prospecto-navegador.md) comprueba
búsqueda, contacto simulado sin permiso de seguimiento, aislamiento de sesión y
atención por el asesor asignado. Con Calendar desconectado, la solicitud queda
en el CRM una sola vez y la agenda permanece vacía. El prospecto ve la pausa
y la reanudación sin recargar. El mensaje recibido durante la pausa queda
para el asesor y Maia atiende el mensaje nuevo después de reanudar.
Con Calendar simulado y conectado, el botón del prospecto confirma la
propuesta y el worker conserva un único evento al repetir la solicitud.
Se verificó el rechazo de otra sesión y de la confirmación sin consentimiento.
La agenda se actualizó sin recargar. Pasaron los tres escenarios en Chromium
y las 54 pruebas de citas y recuperación del backend. La aceptación con
Calendar real sigue pendiente.

## Primera validación de recuperación con procesos reales

En R09-03, Calendar simulado guardó el evento y cerró su conexión. El
prospecto vio la verificación y la tarea periódica volvió a encolar la
operación. El worker recuperó el mismo evento. Chromium confirmó una sola
cita en CRM, una sola escritura en Calendar y el cambio de estado sin F5.
Pasaron los cuatro recorridos de navegador. El [ensayo de terminación de
worker](../testing/worker-recuperacion.md) añade evidencia de R06-04 y R14-02
para avisos de captación con SMTP simulado, cola y PostgreSQL reales.

## Decisiones aplazadas expresamente y cierre

Los accesos/destinatarios de proveedores, presupuesto de evaluaciones reales,
infraestructura concreta de recuperación y disponibilidad de dispositivos
permanecen como condiciones externas. La política para tratarlas está decidida;
no se habilitan por aprobar este diseño ni se oculta que bloquean su aceptación.

La frontera de decisiones de producto Q1–Q13 está cerrada. La etapa 1 vincula
la colección completa al reporte de la misma corrida y registra en el catálogo
qué evidencia previa se puede reutilizar por obligación. Los resultados de la
matriz externa no se usan para aprobar automáticamente los recorridos generales.

Referencias técnicas consultadas para concretar las propuestas:
[contextos de navegador de Playwright](https://playwright.dev/docs/browser-contexts),
[trazas](https://playwright.dev/docs/trace-viewer),
[pruebas de estados de Hypothesis](https://hypothesis.readthedocs.io/en/latest/stateful.html).

## Disciplina para la implementación propuesta

- Separar pruebas de reglas, integración, recorridos de navegador, procesos,
  contratos de proveedores y evaluaciones del modelo real.
- Acordar interfaces públicas antes de añadir tests. Mantener la base de datos
  y la coordinación interna reales cuando se compruebe su composición.
- Usar TDD para cada comportamiento nuevo o defecto reproducido. Distinguirlo
  de una caracterización de comportamiento existente que pase al primer intento.
- Incluir secuencias de estados, carreras, interrupciones y cambios de permisos,
  además de ejemplos aislados de entradas válidas e inválidas.
- Derivar las aserciones de requisitos aprobados y resultados observables;
  evitar que el mismo algoritmo produzca la implementación y la respuesta esperada.
- Registrar vocabulario específico del negocio en `CONTEXT.md` cuando se
  resuelva. Los términos genéricos de testing pertenecen a este diseño.
- Crear ADR solo si una decisión aprobada implica una alternativa descartada,
  un coste de reversión relevante y contexto necesario para futuros lectores.

Las herramientas citadas son propuestas para implementación, los criterios
Q1–Q13 son decisiones aprobadas y los resultados de pruebas actuales conservan
su alcance original.
