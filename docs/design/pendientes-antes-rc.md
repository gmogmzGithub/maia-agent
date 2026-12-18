# Continuidad: preparación antes de RC

22 de noviembre de 2026. Punto de partida para el contexto nuevo solicitado por Guillermo. Registra estado y decisiones pendientes; no autoriza contratar servicios, activar mensajes ni publicar importaciones.

## Decisión más reciente: verificación simulada para el POC

13 de diciembre de 2026. Todavía no existe un negocio registrado, sitio web ni página de Facebook del proyecto. Guillermo decidió aplazar la verificación empresarial y la recepción real de códigos por WhatsApp. El POC continúa con simulación explícita solo en desarrollo, identificada en pantalla y en los datos; no acredita posesión ni activa seguimiento real. Ver [configuración y recorrido](cuentas-y-verificacion.md#alcance-vigente-del-poc--13-de-diciembre-de-2026). La aceptación real permanece pendiente para RC.

## Plantillas comerciales de WhatsApp

Guillermo rechaza el contenido comercial de las plantillas actuales. Que hayan sido aprobadas por Meta y funcionen técnicamente no significa que sean buenas para dar seguimiento ni que Guillermo apruebe sus textos.

Hay que diseñar mejores plantillas y verificarlas con Santiago. Pueden ser una, dos o tres si eso resuelve el seguimiento; **la cantidad todavía no está decidida** y no hay que conservar tres ni redactar una por cada día del ciclo por obligación. El propósito, tono, contenido y cobertura se definirán con Santiago antes de presentar reemplazos a Meta y probarlos en Maia. No hay todavía textos nuevos aprobados. Esta decisión trata de mensajes de WhatsApp, no de las plantillas de contratos de exclusividad.

## Base ya terminada

- Captación aceptada para BETA, incluido su recorrido actual de cuenta, verificación por email y recuperación. Esto no verifica posesión del celular ni sustituye el diseño completo de cuentas.
- Resultados de venta/renta e historial aceptados por Guillermo. Conservan ficha, inmueble, autoría y correcciones; no incluyen valoración automática ni selección de comparables.
- [PR #30](https://github.com/gmogmzGithub/maia-agent/pull/30) fusionado: cierres, EasyBroker, consolidación de arquitectura y actualización de Next.js. Última validación local: 347 pruebas de backend aprobadas, dos omitidas; pruebas, tipos y compilación del frontend correctos. La fusión no acredita despliegue de los servicios.
- EasyBroker implementado y probado con datos ficticios y sandbox oficial. Guillermo indicó que aún no dispone de dos cuentas autorizadas y pidió dejar pendiente la aceptación real. La publicación de importaciones permanece desactivada por defecto.

## Frentes por cerrar

| Frente | Estado y siguiente decisión |
| --- | --- |
| Cuentas y celular | Reglas aprobadas e implementación local de verificación por WhatsApp: propietarios antes de enviar a revisión, prospectos antes de registrar contacto o reservar; borradores sin verificar celular y recuperación por email conservados. Incluye vencimiento, límites, aislamiento por sesión y cambio de número del propietario. El alta real de `maia_verificar_celular` fue rechazada por Meta con `10/2388185`: cuenta aprobada, negocio sin verificar y permisos de gestión/mensajería concedidos. Pendientes: resolver elegibilidad en Meta, aprobar/configurar la plantilla y aceptar entrega real; revisar los recorridos completos de acceso/captación y errores. Ver [diseño y evidencia](cuentas-y-verificacion.md). |
| Contrato definitivo | Exclusividad/comercialización primero, conforme a Q3. Acordar responsable y texto definitivo; implementar plantillas versionadas, consulta de versiones y conservación del PDF exacto emitido. El texto actual sigue siendo de demostración. No ampliar a compraventa/arrendamiento por inferencia. |
| Plantillas de WhatsApp | Diseñar pocos mensajes que sirvan al seguimiento y verificarlos con Santiago. No fijar aún número ni contenido. Después tramitar aprobación de Meta, sincronización y pruebas reales. |
| Operación continua de WhatsApp | Credencial adecuada para operación continua y comprobación del seguimiento real. Su aplazamiento previo sigue vigente; no reactivar ciclos ni permisos por preparar esta etapa. |
| EasyBroker real | Último bloque de la [cola de pruebas](../testing/tablero-antes-rc.md#g-easybroker-al-final-de-la-cola--r11). Tras el TDD aislado, preparar la membresía y el inventario de prueba en dos cuentas autorizadas. Configurar los servicios y conectar las cuentas. Validar procedencia, privacidad, exclusiones, bajas, reimportación y fallos; medir barrido y latencia con volumen real antes de aceptar la integración como operativa. |
| Acompañamiento posintención | Incremento 5 todavía pospuesto. Santiago debe validar procesos de compra/renta, checklist, responsables y recordatorios. Acordar cuándo retomarlo respecto de RC; la aceptación de GA sí lo incluye. El registro de un cierre no implementa este acompañamiento. |
| Interfaz | Rediseño general y revisión de recorridos/móvil al final, como pidió Guillermo. La interfaz funcional existente no equivale a ese rediseño. |
| Operación de RC | Decidir producto AWS, región, capacidad y presupuesto con mediciones. Preparar copias externas, custodia separada de claves, restauración conjunta comprobada de base y archivos, actualización/recuperación, drenaje acotado y corte con un solo entorno procesando. Conservar conversaciones, citas, referencias y ciclos sin duplicar acciones. |

## Cómo retomar

1. Leer este documento y `docs/architecture/code-structure.md`; comprobar rama, estado del árbol y versión fusionada antes de editar. No leer archivos de credenciales ni hacer cambios de Git sin autorización vigente.
2. Retomar cuentas desde la implementación local y las reglas aprobadas el 13 de diciembre; completar configuración y aceptación real de WhatsApp y revisar los recorridos de acceso/captación. No volver a diseñar EasyBroker como si faltara implementarlo.
3. Separar decisiones de producto, código pendiente y configuración/aceptación externa. Definir criterios concretos de salida para RC con Guillermo; no declarar RC lista por tener pruebas automáticas aprobadas.
4. Reservar la revisión del contenido comercial para Santiago. No presentar las plantillas actuales ni una propuesta nueva como aprobadas por él.
5. Mantener notas de voz, selección de comparables y valoración automática como trabajo posterior. La valoración automática no condiciona GA conforme a Q240.

## Inventario de pruebas previo a RC

El [tablero de pruebas](../testing/tablero-antes-rc.md) concentra la secuencia, las casillas verificadas y las intervenciones humanas pendientes. Actualizar allí el avance de cada bloque y enlazar su informe de evidencia.

El [análisis de brechas del 18 de diciembre](../testing/brechas-antes-rc.md) recorre las 88 obligaciones, identifica evidencia reutilizable y propone el orden de las pruebas automáticas, manuales y operativas. El siguiente bloque propuesto es la competencia de dos prospectos por el mismo horario en dos sesiones con Calendar simulado.

El PR #32 se fusionó en `8cea954`. Su referencia es 943 pruebas de backend
aprobadas, 109/109 escenarios simulados (107/107 críticos) y cuatro recorridos
Chromium. Cubrió 95.78% de líneas y 90.73% de ramas. Los mínimos son 93% de
líneas y 90% de ramas. El 99% corresponde a los escenarios definidos y todos
los críticos deben aprobar. Los [recorridos](tdd-general-recorridos.md) fijan
las obligaciones. La [aceptación externa](../testing/aceptacion-externa.md)
registra proveedores y dispositivos independientemente.

Tras corregir la recuperación, pasaron 944 pruebas de backend y quedaron
omitidas las dos comprobaciones opcionales con Haiku real. La matriz conservó
109/109 escenarios y 107/107 críticos aprobados. La cobertura fue 95.78% de
líneas y 90.71% de ramas. Pasaron los cuatro recorridos de Chromium, la
compilación de Next.js y la comprobación de creación y lectura de una
conversación por el proxy. Ruff pasó y la comprobación de migraciones quedó limpia.

| Frente | Evidencia disponible | Prueba pendiente y criterio |
| --- | --- | --- |
| Navegador y CRM, cuentas y recuperación (R01–R02) | Chromium comprueba alta, verificación por correo archivado, recuperación y cierre de la sesión anterior. El backend comprueba verificación simulada, vencimiento, límites y aislamiento. [Navegador](../testing/captacion-navegador.md). | Probar cambio de celular, permisos del equipo y enlaces vencidos en navegador. Recibir y usar enlaces y códigos reales cuando se habiliten sus proveedores. |
| Navegador y CRM, captación (R03–R06, R13) | Chromium completa el formulario de vivienda, recupera cuatro familias de borrador con fotos, conserva las ediciones locales en un conflicto entre sesiones y rechaza el acuerdo anterior tras corregir el precio. La competencia manual y automática conserva una transición y un aviso por canal en PostgreSQL. [Chromium](../testing/captacion-navegador.md), [publicación concurrente](../testing/aceptacion-externa.md). | Probar un conflicto con archivos en carga, ubicación rural por referencia, archivos reales, caída de red, arrastre externo, PDF y Maps/Places. Repetir la invalidación con una renovación. Repetir la carrera con el worker consumiendo la cola y observar el resultado en ambos navegadores. Revalidar en dispositivos físicos. |
| Prospectos y agente (R07–R08) | Chromium comprueba contacto sin permiso de seguimiento, aislamiento y entrega al asesor asignado de mensajes durante la pausa. [Evidencia](../testing/prospecto-navegador.md). | Dar y retirar consentimiento desde el navegador, competir con el envío, comprobar traspaso y recepción real del asesor y probar conversaciones de varios turnos con cambios en el inventario. Evaluar el corpus acordado con presupuesto para el modelo real y criterios por situación. |
| Agenda, citas y seguimiento (R09–R10) | Chromium confirma un único evento con Calendar simulado, incluida la pérdida de respuesta. La matriz cubre competencia, cambios y bajas. El piloto comprimido de WhatsApp aportó evidencia real de su alcance técnico. | Competir por el mismo horario en dos sesiones. Comprobar reprogramación, cancelación y baja concurrente con el CRM abierto y resultados concordantes. Repetir con Calendar autorizado. Cerrar operación continua y validar el seguimiento comercial tras las decisiones de contenido. |
| Cierres (R12) | Guillermo aceptó venta/renta e historial. El navegador comprobó borrador, confirmación, centavos, corrección, anulación y reapertura con PostgreSQL temporal. [Evidencia](../testing/next-seguridad-2026-11-22.md). | Repetir venta y renta desde la propiedad, comprobar quién corrigió o anuló, reversión autorizada, reventa o renta nueva, historial persistente y privacidad pública. Verificar en dispositivos previstos. |
| Operación (R14–R15) | Calendar recuperó una respuesta perdida con procesos reales. El worker recuperó un aviso de captación y mostró dos ambiguos sin duplicar envíos en 82.68 s desde la disponibilidad. [Ensayo de caída](../testing/worker-recuperacion.md). | Medir latencia y colas con carga normal y de estrés según Q10. Ensayar pérdida del servidor y restaurar juntos base, archivos, permisos y referencias aplicando Q12. Registrar duración y operaciones confirmadas, con transmisiones externas desactivadas durante la restauración. |
| Aceptación con proveedores y dispositivos | Telegram y correo tienen contratos y pruebas de canales. Calendar y Maps/Places tienen evidencia aislada. El piloto WhatsApp cubrió su configuración y plantillas de entonces. EasyBroker tiene contrato y sandbox oficial. [WhatsApp](../testing/cuarto-incremento.md), [EasyBroker](../testing/easybroker.md). | Confirmar Telegram en chat privado, enlace del asesor y recepción de correo con PDF y enlaces. Probar WhatsApp real para OTP, avisos y plantillas vigentes, y Calendar y Maps/Places con permisos y restricciones finales. Verificar Safari/iPhone, Android, teclado, archivos físicos y S3 con IAM/CORS y restauración. EasyBroker espera dos cuentas reales autorizadas para aislamiento, privacidad, volumen y recuperación. |

El contrato definitivo depende del responsable, contenido y versionado. Hasta
resolverlos, se puede comprobar la aceptación del acuerdo de demostración. Las
pruebas del rediseño general dependen del diseño final y su alcance móvil. Las
del acompañamiento posintención dependen de que Santiago valide procesos,
checklist, responsables y recordatorios, y de acordar su fase. Las pruebas de
seguimiento comercial con plantillas nuevas dependen de la revisión con
Santiago, aprobación de Meta y configuración. Los recorridos vigentes se
pueden probar mientras se resuelven esas decisiones.

### Recorrido real de captación en pausa

13 de diciembre de 2026. `main` se actualizó por avance rápido a `8cea954` con
el árbol limpio. El CRM del sandbox respondió, pero nueve archivos de Python
del backend y del worker no coincidieron con `main`. Se ejecutó el recorrido
de Chromium con un laboratorio construido desde `main`. «Casa con patio»
seguía presente y no se modificó. El sandbox tiene Telegram configurado, con
cero asesores activos que tengan a la vez usuario y chat vinculados. Guillermo
pidió mantener el recorrido real en pausa. No se enviaron mensajes reales.

Al retomarlo, comprobar primero la versión del entorno y acordar la cuenta
propietaria y un asesor con sesión de CRM y chat privado habilitados. Autorizar
los destinos antes de enviar la solicitud nueva, porque enviar, aprobar,
aceptar y publicar pueden generar avisos distintos. Tras pulsar **Solo aprobar**
en el CRM, el propietario debe abrir y aceptar el acuerdo en su propia sesión,
con **Por atender** ya abierto. Antes de publicar, el asesor debe confirmar un
solo aviso de **Exclusividad aceptada** en su chat, abrir el enlace con su
sesión y comprobar que muestra el expediente asignado. Después se publica y
se verifica el catálogo y el historial de avisos del propietario.

### Avance del 16 de diciembre de 2026

Chromium comprobó el alta, la verificación por correo archivado y la
recuperación desde otra sesión. La contraseña anterior, la sesión que ya
estaba abierta y el enlace de recuperación usado pierden acceso. Quedan
pendientes el cambio de celular y la entrega en un buzón real.

Chromium también comprobó R04-03 con una corrección de precio. La versión
anterior se rechazó con HTTP 422 y no generó aviso ni publicación. El
propietario vio el precio actualizado sin recargar y tuvo que confirmar de
nuevo. Quedan pendientes la variante de renovación y la competencia entre
publicación manual y automática. [Evidencia de navegador](../testing/captacion-navegador.md).

La corrida limpia aprobó los cinco recorridos de Chromium. También pasaron
56 pruebas de backend de captación, correo y publicación, 107 pruebas del
frontend, la comprobación de tipos y el proxy de conversación.

El remoto conserva `8cea954` en `main`. El sandbox conserva las nueve
diferencias de código detectadas en el backend y el worker y sigue sin un
asesor activo con usuario y chat privado vinculados. Los avisos reales siguen
en pausa.

### Avance del 18 de diciembre de 2026

El formulario de vivienda llegó a revisión desde Chromium. Se recuperaron
datos y fotos de vivienda, local, nave y rancho tras volver a iniciar sesión.
La otra cuenta recibió HTTP 404 al consultar una foto privada de cada borrador.
El formulario impidió avanzar con cuatro fotos y permitió continuar con cinco. [Recorrido](../testing/captacion-navegador.md).

En la publicación concurrente, PostgreSQL confirmó la espera por el mismo
bloqueo cuando llegó primero el CRM y cuando llegó primero la tarea. El primer
orden reproducía una autorización en cola para una ficha ya publicada. Tras
corregirlo, CRM y propietario ven la publicación, el catálogo sirve la ficha
y el historial tiene una transición. El sistema prepara un aviso para cada
canal, correo, WhatsApp y Telegram. [Prueba OWN-09](../testing/aceptacion-externa.md).

Pasaron seis recorridos de Chromium, 107 pruebas del frontend y 946 pruebas
del backend, con dos casos opcionales omitidos. La matriz aprobó 109/109
escenarios y 107/107 críticos. La cobertura fue 95.79% de líneas y 90.71% de
ramas. Ruff, la comprobación de tipos y la comprobación de migraciones pasaron.

En una corrida posterior pasaron los dos recorridos de borradores en Chromium
y las 107 pruebas del frontend. R03-02 comprobó el rechazo de un guardado
con revisión antigua, la recuperación de los cambios locales al recargar y
el guardado posterior sobre la revisión vigente. [Evidencia](../testing/captacion-navegador.md).

Referencias: [entrevista de siguientes etapas](siguiente-etapa-easybroker-cuentas-contratos-gui-rc.md), [cuentas](cuentas-y-verificacion.md), [acompañamiento](quinto-incremento-acompanamiento.md), [criterios RC/GA](acuerdos-q215-q240.md#5-criterios-de-fases), [seguimiento y plantillas](../testing/cuarto-incremento.md), [aceptación pendiente de EasyBroker](../testing/easybroker.md).
