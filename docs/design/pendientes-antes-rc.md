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
| EasyBroker real | Configurar cifrado y servicios; conectar al menos dos cuentas autorizadas cuando existan. Validar procedencia, privacidad, exclusiones, bajas, reimportación y fallos; medir barrido y latencia con volumen real antes de aceptar la integración como operativa. |
| Acompañamiento posintención | Incremento 5 todavía pospuesto. Santiago debe validar procesos de compra/renta, checklist, responsables y recordatorios. Acordar cuándo retomarlo respecto de RC; la aceptación de GA sí lo incluye. El registro de un cierre no implementa este acompañamiento. |
| Interfaz | Rediseño general y revisión de recorridos/móvil al final, como pidió Guillermo. La interfaz funcional existente no equivale a ese rediseño. |
| Operación de RC | Decidir producto AWS, región, capacidad y presupuesto con mediciones. Preparar copias externas, custodia separada de claves, restauración conjunta comprobada de base y archivos, actualización/recuperación, drenaje acotado y corte con un solo entorno procesando. Conservar conversaciones, citas, referencias y ciclos sin duplicar acciones. |

## Cómo retomar

1. Leer este documento y `docs/architecture/code-structure.md`; comprobar rama, estado del árbol y versión fusionada antes de editar. No leer archivos de credenciales ni hacer cambios de Git sin autorización vigente.
2. Retomar cuentas desde la implementación local y las reglas aprobadas el 13 de diciembre; completar configuración y aceptación real de WhatsApp y revisar los recorridos de acceso/captación. No volver a diseñar EasyBroker como si faltara implementarlo.
3. Separar decisiones de producto, código pendiente y configuración/aceptación externa. Definir criterios concretos de salida para RC con Guillermo; no declarar RC lista por tener pruebas automáticas aprobadas.
4. Reservar la revisión del contenido comercial para Santiago. No presentar las plantillas actuales ni una propuesta nueva como aprobadas por él.
5. Mantener notas de voz, selección de comparables y valoración automática como trabajo posterior. La valoración automática no condiciona GA conforme a Q240.

Referencias: [entrevista de siguientes etapas](siguiente-etapa-easybroker-cuentas-contratos-gui-rc.md), [cuentas](cuentas-y-verificacion.md), [acompañamiento](quinto-incremento-acompanamiento.md), [criterios RC/GA](acuerdos-q215-q240.md#5-criterios-de-fases), [seguimiento y plantillas](../testing/cuarto-incremento.md), [aceptación pendiente de EasyBroker](../testing/easybroker.md).
