# Escenarios pendientes de aceptación real

13 de diciembre de 2026. Alcance confirmado por Guillermo: pruebas a través de
API de cliente/CRM, entradas del worker y webhooks; proveedores externos
simulados. Objetivo: al menos 99% de escenarios modelados y 100% de los críticos.
Las aprobaciones y la recepción física siguen siendo criterios independientes.

Resultado final local, tras ejecutar toda la suite desde cero:

- **109/109 escenarios modelados aprobados (100%).**
- **107/107 críticos aprobados (100%).**
- **943 pruebas aprobadas, 2 opcionales de Haiku real omitidas.**
- **66 casos nuevos**, incluidos contratos, carreras, fallos y comprobación de CI.
- Cobertura general: **95.78% de líneas (8325/8692)** y **90.73% de ramas (2446/2696)**.
- Ruff correcto; sin migraciones nuevas. La nueva configuración de CI quedó
  preparada; esta evidencia corresponde a ejecución local, no a un run remoto.

La ejecución local posterior a la corrección del worker aprobó 944 pruebas,
109/109 escenarios modelados y 107/107 críticos. La cobertura fue 95.78% de
líneas y 90.71% de ramas. TEAM-05 incluye el reintento autorizado con otro
worker activo. La ejecución omitió las dos comprobaciones opcionales de Haiku real.

OWN-09 incluye la competencia entre la acción de publicar del CRM y la tarea
automática en dos conexiones reales a PostgreSQL. Se observó el bloqueo en
ambos órdenes. Si el CRM ganaba, la ficha quedaba publicada y su autorización
seguía en cola. Tras la corrección, ambas vistas indican publicación y se
registra una transición con un aviso por canal. La tarea se invoca por su
entrada registrada en la prueba y los avisos quedan preparados localmente.

## Qué significa el porcentaje

La [matriz ejecutable](escenarios-externos.json) define **109 escenarios**, con
identidad, familia, comportamiento esperado, criticidad y referencias concretas
a pruebas. Hay **107 críticos**. El denominador se fija por riesgos y contratos,
no por el número de líneas que falte ejecutar.

El lanzador recolecta primero todos los IDs de pytest sin filtros, con la
misma configuración de la suite, y los compara con los IDs exactos de JUnit,
incluidos los parámetros. Vincula ambos archivos con un identificador nuevo
por ejecución. Rechaza reportes parciales, de otra ejecución, con IDs repetidos
o inesperados, y referencias de la matriz fuera de la colección.
Las pruebas fallidas bloquean. Un escenario omitido no cuenta como aprobado.
La matriz externa vigente no tiene excepciones autorizadas.

El comprobador también rechaza matrices vacías, identificadores duplicados,
criticidad ambigua y referencias vacías. Compara enteros antes de redondear.

La matriz reúne regresiones existentes y pruebas nuevas. No se presenta una
regresión que ya pasaba como un ciclo TDD nuevo. Los fallos descubiertos en este
trabajo sí se reprodujeron antes de corregir el código.

Este porcentaje **no** significa 99% de situaciones posibles del mundo real,
99% de disponibilidad, ni 99% de aceptación de producción. La cobertura general
del backend mantiene sus mínimos independientes: 93% de líneas y 90% de ramas.

## Análisis de riesgos y límites

| Familia | Riesgo principal | Evidencia automatizada | Aceptación externa que conserva |
| --- | --- | --- | --- |
| Posesión de celular | Confirmar otra identidad, filtrar códigos, abuso o envío falso | API completa de inicio/confirmación; sesiones distintas, expiración, revocación, límites, concurrencia, modo POC y recibos incorrectos | Elegibilidad y plantilla de autenticación de Meta; código recibido en teléfono controlado; copiar/abrir en dispositivos reales |
| Avisos al propietario | Perder una actualización, enviar contenido privado o duplicar al reintentar | Hitos, destinatario vigente, audiencias independientes, contenido congelado, rollback, callbacks firmados y recuperación tras caída | Aprobación/configuración de plantillas y recepción física de aprobación, publicación y actualización |
| Conversación WhatsApp | Vincular contexto ajeno, reservar por otro remitente o responder fuera de ventana | Identidad y prefijo mexicano, botones, firmas, cuenta/número, baja, audio sin transcripción y revalidación de propiedades | Número productivo, dispositivos físicos, cuenta y permisos reales |
| Seguimiento | Seguir tras baja/pausa/cita, usar datos viejos o duplicar tras una caída | Reloj controlado de 28 días, revisión antes de envío, credencial caducada, respuesta entrante, plantillas y cierre del piloto | Operación continua, latencia/carga reales y calendario natural; contenido comercial con Santiago |
| Correo | Confundir aceptación con recepción, reenviar tras incertidumbre o revivir un rebote | HTTPS simulado, PDF privado, idempotencia, firma de bytes, desorden de eventos, rebotes y resultado independiente por canal | Bandeja real, PDF y enlace correctos en los clientes de correo usados; verificación por destinatario |
| Equipo / Telegram | Enviar datos a un grupo o asesor equivocado; ocultar incidencias | Chat privado, permisos, reasignación, fanout atómico, fallos independientes y recuperación sin reenvío | Recepción en el chat privado vigente y enlaces con la sesión real del asesor |
| Calendar | Doble reserva o confirmar una operación de resultado desconocido | Competencia por recursos, ETag, verificación del mismo evento, respuesta perdida, OAuth y cambios externos | Cuenta/permisos/calendario reales y comportamiento bajo carga |
| EasyBroker | Mezclar cuentas o publicar datos privados, caducados o de un origen incorrecto | Aislamiento, permisos, fuente principal, precio oculto, caducidad, cambio de configuración, leases y continuidad | Dos cuentas autorizadas, volumen real, formatos presentes y barrido con el worker desplegado |
| Archivos / video | Perder el original, exponer un objeto privado o filtrar diagnósticos | Estados recuperables, cancelación, rangos y errores validados contra el modelo del SDK S3; FFmpeg real con archivos sintéticos | S3/IAM/CORS reales, archivos y redes de dispositivos reales; respaldo y restauración conjunta |
| Maps / Places | Exponer ubicación privada o inventar componentes ausentes | Sesión, cuota, autorización, separación público/privado y alternativa manual | Cobertura geográfica y restricciones de claves en el entorno final; interacción física con el mapa |

Los documentos históricos contienen listas aún abiertas y pruebas posteriores
ya aceptadas. Se contrastaron [WhatsApp](whatsapp-setup.md),
[piloto técnico aceptado](cuarto-incremento.md),
[avisos al propietario](actualizaciones-propietario.md),
[correo](resend-beta.md), [EasyBroker](easybroker.md) y
[pendientes antes de RC](../design/pendientes-antes-rc.md).
No se vuelve a declarar que WhatsApp nunca tuvo una prueba real: el piloto
comprimido fue aceptado. Su alcance no incluye OTP ni los avisos nuevos al propietario.

## Modelo de fallos usado

Se distinguen estos momentos; no se reducen todos a una excepción genérica:

1. Antes de adquirir el trabajo: configuración, permisos y vigencia incorrectos
   bloquean sin transmitir.
2. Después de adquirirlo y antes de transmitir: un segundo worker no adquiere
   otro envío del mismo aviso.
3. Después de transmitir, sin respuesta HTTP utilizable: el resultado permanece
   incierto; no se interpreta como rechazo seguro.
4. El webhook llega antes de la respuesta HTTP: la confirmación del proveedor
   prevalece incluso si después llega un timeout o rechazo contradictorio.
5. El proceso termina después de transmitir: mantenimiento conserva la
   incertidumbre y un recibo firmado tardío puede resolverla, sin repetir el envío.
6. Recibos duplicados o desordenados: no degradan `read` o `delivered`.
7. Cambio comercial entre preparación y envío: revalidar contexto, permiso,
   destinatario, publicación, plantilla y ventana; omitir lo que perdió vigencia.
8. Caída de un canal: el otro conserva su resultado y su siguiente paso.

`httpx.MockTransport` sustituye HTTP externo, no la coordinación interna del
worker. Los callbacks nuevos entran por la ruta firmada y pasan por el worker;
sus resultados se consultan desde la API. La prueba concurrente usa dos hilos,
conexiones de base separadas y PostgreSQL de pruebas. La caída se inyecta desde
el transporte antes del retorno de HTTP; no equivale a matar un contenedor real.

El almacenamiento nuevo usa `botocore.stub.Stubber`, que valida operaciones y
respuestas contra el modelo del SDK, con credenciales ficticias explícitas.
Eso amplía la comprobación respecto de un objeto Python que imita S3, pero
no verifica IAM, CORS, red ni durabilidad del servicio real.

El [ensayo de recuperación](worker-recuperacion.md) fuerza además `SIGKILL` al
worker durante tres entregas de captación. Usa cola y PostgreSQL reales en el
laboratorio y un servidor SMTP simulado. La aceptación con Telegram, Resend,
Meta y el worker desplegado conserva sus propios criterios.

## Fallos reproducidos primero y corregidos

| Caso | Rojo observado | Corrección y verde |
| --- | --- | --- |
| Recibo del propietario demasiado largo | Error de base de datos al guardar más de 128 caracteres | Validar tipo, contenido y longitud antes de afirmar envío; resultado incierto y sin reenvío |
| Recibo de OTP de tipo incorrecto | Booleano, número, objeto, espacios o longitud excesiva figuraban como enviados | Exigir identificador textual utilizable; conservar incertidumbre sin acreditar posesión |
| Recibo conversacional de tipo incorrecto | `None`, booleano, número u objeto se convertían a texto y acreditaban envío | Conservar el tipo original y validarlo antes de guardar el identificador |
| Autenticación Unicode del webhook | GET y POST provocaban `TypeError` y error 500 | Comparar bytes en tiempo constante y responder 403 |
| Recibo de correo con solo espacios | El CRM mostraba `sent` con un identificador inutilizable | Conservar resultado incierto y no ofrecer reintento |
| Diagnóstico privado de S3 | Un mensaje del proveedor aparecía en el traceback del log | Registrar solo el tipo del error; conservar respuesta 503 sin diagnóstico privado |
| Catálogo Meta malformado | Una respuesta vacía de estructura podía invalidar plantillas aprobadas; registros, botones y paginación incorrectos fallaban sin clasificación o truncaban el catálogo | Validar estructura, registros, componentes y cursor de continuación antes de modificar el catálogo local |

La prueba adicional del bloqueo de CI falló primero porque no existía el
comprobador; después se verificaron parámetros omitidos/fallidos, referencias
ausentes, umbral de 99% y exigencia independiente de todos los críticos.

## Qué no puede cerrar la simulación

Estos criterios **siguen pendientes** aunque la matriz automatizada pase:

| Criterio | Evidencia necesaria para cerrarlo |
| --- | --- |
| OTP por WhatsApp | Plantilla elegible/aprobada, credencial autorizada, código recibido y confirmado por su destinatario; vencimiento y cambio de número desde dispositivo real |
| Avisos WhatsApp al propietario | Recepción de cada clase de plantilla, enlace a la sesión/captación correcta, estados de Meta y ausencia de duplicados en el teléfono |
| Operación continua | Credencial adecuada, observación del worker desplegado, reinicio/corte controlado sin dos entornos transmitiendo y seguimiento de latencia/cola |
| Contenido comercial | Revisión de Santiago y Guillermo. La aprobación de Meta no aprueba la calidad del mensaje |
| Identificadores Meta sin teléfono | La documentación actual contempla BSUID y usuarios cuyo teléfono no se incluye. El modelo de Maia sigue ligado al teléfono. Definir y aceptar esa compatibilidad antes de afirmar soporte para esos remitentes; nunca inventar un teléfono para vincularlos |
| EasyBroker | Dos cuentas reales autorizadas, carga representativa, aislamiento y recuperación observados en el entorno desplegado |
| Almacenamiento y recuperación | Bucket y permisos efectivos, copia externa de base/archivos, claves recuperables por separado y restauración conjunta en un entorno aislado, con evidencia de integridad |
| Dispositivos y correo | Safari/iPhone, Android, teclado, enlaces, adjuntos, archivos reales grandes/HEIC y recepción en los clientes de correo previstos |
| Calendar y mapas | Cuentas, permisos, restricciones y muestras reales en el entorno de salida; conservar cada validación previa con su alcance |

La restauración de infraestructura AWS, el contrato definitivo, el rediseño
general y el incremento 5 no tienen una implementación completa que pueda
acreditarse mediante esta matriz. Permanecen en el plan previo a RC o GA según
lo ya acordado; no se implementan funciones nuevas para llenar un porcentaje.
No hay una afirmación de RC lista ni de recepción física por tener pruebas verdes.

## Ejecución y criterio de salida

Desde `backend`, con PostgreSQL de pruebas y FFmpeg/FFprobe disponibles:

```sh
uv run python scripts/run_scenario_suite.py
uv run coverage json
uv run python scripts/check_coverage.py
```

No usar `--append`. El lanzador genera la colección y el reporte JUnit de la misma corrida.
CI instala FFmpeg para que las pruebas de video no se omitan silenciosamente.
Los dos casos opcionales de Haiku real siguen fuera de la matriz determinista;
requieren habilitación explícita y no demuestran comportamiento universal del modelo.

Si se añade un contrato soportado o aparece un fallo nuevo, añadir su escenario
y sus criterios a la matriz, reproducir el fallo y corregirlo. No eliminar o
reclasificar escenarios para aprobar el umbral.

Referencias externas consultadas para revisar los contratos:
[webhooks e identificadores de Meta](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages),
[errores de Calendar](https://developers.google.com/workspace/calendar/api/guides/errors),
[versiones y ETags](https://developers.google.com/workspace/calendar/api/guides/version-resources),
[contrato público de Resend](https://github.com/resend/resend-openapi/blob/main/resend.yaml),
[validación del Stubber de Botocore](https://github.com/boto/botocore/blob/develop/docs/source/reference/stubber.rst).
