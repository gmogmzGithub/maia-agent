# Cuentas y verificación

## Alcance vigente del POC · 13 de diciembre de 2026

Guillermo aclaró que opera como persona física y aún no existe un negocio registrado, sitio web ni página de Facebook para este proyecto. La verificación empresarial y la recepción real de códigos por WhatsApp se aplazan. El POC continúa con códigos simulados únicamente en desarrollo; la aceptación real sigue pendiente para RC.

Para iniciar este modo en el entorno local existente, conservando la configuración de correo y Google:

```sh
docker compose -f compose.yaml -f compose.resend.yaml -f compose.google.yaml -f compose.poc.yaml up -d --build
```

`compose.poc.yaml` activa `PHONE_VERIFICATION_SIMULATED=true` en backend y worker. Requiere el `DEBUG` de desarrollo existente; arrancar con esa opción y `DEBUG=false` falla explícitamente. Sin la opción, Maia conserva el transporte real y no ofrece códigos de prueba. No hay conmutación por parámetros del navegador ni fallback automático si falla Meta.

La pantalla muestra «Prueba local» y el código generado, sin enviar mensajes. Los códigos conservan vencimiento, consumo, límites y aislamiento por sesión. Solo se guarda su comprobación HMAC; el código de desarrollo se reconstruye para la sesión autorizada y no se escribe en logs ni en la cola. La evidencia simulada se marca en cuentas y conversaciones: al desactivar el modo deja de autorizar captaciones y reservas que exijan verificar celular. Las conversaciones simuladas no crean ni ejecutan ciclos de seguimiento real, aunque se marque la preferencia de seguimiento.

Las pruebas automáticas recorren registro, bloqueo previo al correo verificado, verificación de email, borrador con cinco fotos, bloqueo de envío sin celular, cierre/reinicio de sesión, conservación del borrador, código simulado y envío a revisión. Estos resultados validan el recorrido del POC; no prueban posesión del celular ni entrega real de WhatsApp.

Validación de esta etapa: 375 pruebas de backend aprobadas, 2 omitidas; 71 pruebas de frontend aprobadas; tipos, Ruff, comprobaciones Django y compilación en Docker correctos. La migración `0022_simulated_phone_verification` quedó aplicada localmente. Se comprobó en el contenedor activo la generación y el consumo de un código simulado sin transporte externo, además del proxy real del website. La aceptación manual por Guillermo y la recepción real siguen pendientes.

## Inicio de la etapa: perfiles acordados · 13 de diciembre de 2026

Guillermo autorizó retomar este frente con la plataforma funcionando localmente y aceptó esta separación:

| Perfil | Cuenta y acceso acordados |
| --- | --- |
| Propietario | Cuenta para gestionar sus inmuebles. Se parte del registro, acceso, verificación por email y recuperación existentes. |
| Equipo | Cuenta creada por un administrador para acceder al CRM; no registro público para obtener acceso al equipo. |
| Prospecto | Puede buscar y conversar sin cuenta. Para pedir contacto o agendar verifica su celular, sin crear una cuenta ni contraseña. |

La confirmación actual de «número bien escrito» no verifica posesión: hay que sustituirla por una comprobación real en el alcance acordado. La verificación del número no acredita titularidad de un inmueble, no concede permisos del equipo y no sustituye el consentimiento independiente para seguimiento por WhatsApp.

**Canal acordado:** WhatsApp para entregar el código de verificación del celular. Este acuerdo no aprueba textos ni sustituye la revisión de las plantillas de seguimiento con Santiago.

**Momento acordado para propietarios:** pueden guardar borradores sin verificar el celular; deben verificarlo antes de enviar la captación a revisión. La verificación por email existente se conserva, incluidos sus requisitos de acceso.

Las reglas siguientes fueron aprobadas por Guillermo para implementación. La configuración de Meta y la aceptación de entrega real siguen pendientes.

### Reglas aprobadas · 13 de diciembre de 2026

- **Proveedor:** reutilizar la conexión directa con Meta WhatsApp Cloud API, sujeta a comprobar la disponibilidad de una plantilla de autenticación aprobada y credenciales operativas. El código actual en `backend/worker/whatsapp.py` ya transporta mensajes por Cloud API; su entrega persistente depende de conversaciones y seguimiento, por lo que no se debe reutilizar sin adaptar esas dependencias para la verificación de cuentas.
- **Código:** seis dígitos aleatorios, un solo uso y vigencia de cinco minutos. Vincularlo al número, propósito y cuenta o sesión que lo solicitó. Guardar una comprobación protegida del código, sin registrarlo en logs ni exponerlo al agente.
- **Reenvío y límites:** esperar 60 segundos entre solicitudes; máximo cinco envíos por hora y diez por día por número, con límites adicionales por cuenta/sesión e IP. Cinco errores de código bloquean nuevas comprobaciones durante 15 minutos. Reenviar no reinicia los contadores y sustituye el código anterior.
- **Fallos de entrega:** conservar el borrador y mostrar el estado real. Una petición de envío no verifica el número. No repetir automáticamente un envío cuyo resultado sea incierto.
- **Conversación en WhatsApp:** el remitente de un mensaje entrante validado identifica el número para acciones dentro de esa conversación; no verifica por sí solo una cuenta o sesión del website ni autoriza acceso a otras conversaciones.
- **Cambio de número del propietario:** sesión autenticada, confirmación de contraseña y código al número nuevo; conservar el anterior hasta completar el cambio y avisar al email verificado. Perder el celular no impide recuperar la contraseña por email. El número nuevo requiere su propia verificación.
- **Prospectos:** la verificación pertenece a la sesión y al número comprobados; no crea contraseña ni permite recuperar historiales de otras sesiones por compartir teléfono. Cambiar el número invalida esa comprobación.

La colección de Meta documenta plantillas de autenticación con botón para copiar el código. La [guía de autenticación de 360dialog](https://docs.360dialog.com/docs/resources/authentication-messages) especifica el uso de plantillas de autenticación para códigos por WhatsApp. La duración del código se comprobará en Maia, independientemente del plazo de entrega del proveedor. La configuración real y la aceptación de entrega siguen pendientes.

### Implementación local

- `datalayer/phone_verification.py` conserva comprobaciones HMAC, caducidad, consumo y límites compartidos en PostgreSQL. Cada comprobación pertenece a su cuenta o conversación y navegador. Cambiar el número candidato invalida los códigos anteriores, incluso si luego se vuelve al número original. Cambiar la contraseña invalida los códigos pendientes de la cuenta.
- `api/phone_verification.py` exige sesión y CSRF; solo una prueba válida permite verificar el celular del propietario o registrar al prospecto. La misma operación confirma el contacto y guarda su preferencia independiente de seguimiento. La recuperación por email existente se conserva.
- Los límites por número y cuenta/sesión son 1 envío por minuto, 5 por hora y 10 por día, con ventanas móviles. Como protección adicional, una IP admite 30 por minuto, 300 por hora y 1000 por día; 50 errores de código bloquean esa IP durante 15 minutos. El límite de errores por número y cuenta/sesión es 5. Se usa la IP del par HTTP, sin confiar en cabeceras proporcionadas por el cliente; los límites adicionales contemplan un proxy compartido.
- `worker/phone_verification.py` envía una plantilla de autenticación por la conexión existente con Meta. El envío se ejecuta una sola vez, durante la solicitud HTTP y fuera de transacciones, con espera acotada. El código existe solo en memoria durante el envío; la cola y los mensajes del agente no lo reciben. Los resultados inciertos no generan reintentos automáticos. Una recarga permite recuperar el identificador del código pendiente sin reenviar.
- La migración `0021_phone_verification` añade evidencia separada a cuentas y conversaciones. Los teléfonos históricos del website no se consideran verificados. El remitente de WhatsApp solo acredita su número dentro de su conversación de ese canal.
- El propietario verifica y cambia su número desde su cuenta. El cambio requiere contraseña y código nuevo, conserva el número anterior hasta completar y genera aviso al email. Los borradores no exigen celular verificado; enviar a revisión sí. Las reservas del website y sus herramientas comprueban la evidencia, además de los formularios.

### Configuración y aceptación externa pendientes

Configurar `WHATSAPP_AUTH_TEMPLATE` con el nombre de una plantilla de autenticación aprobada y `WHATSAPP_AUTH_LANGUAGE` con su idioma exacto (valor inicial `es_MX`). La plantilla debe incluir botón para copiar código, indicar cinco minutos y limitar su entrega a un plazo compatible con esa vigencia. Se reutilizan los ajustes existentes de Cloud API. Sin nombre de plantilla, solicitar códigos devuelve indisponibilidad y conserva el avance.

Comprobar elegibilidad de la cuenta de Meta, aprobación de la plantilla, credencial operativa y recepción real desde móvil y escritorio. Probar vencimiento, errores, reenvío, cambio de número, recuperación por email y conservación de borradores con esa configuración. Las pruebas locales utilizan transporte simulado; no equivalen a aceptación con WhatsApp real.

### Validación local · 13 de diciembre de 2026

Backend: 367 pruebas aprobadas y 2 omitidas. La suite de verificación incluye 20 casos, entre ellos solicitudes concurrentes al mismo número, códigos anteriores después de cambiar el candidato, aislamiento entre navegadores, recuperación del código pendiente tras recarga y bloqueo de reservas con teléfonos históricos sin verificar. Frontend: 70 pruebas aprobadas, incluidas 3 pruebas del componente en DOM para reanudación, doble clic y respuestas tardías de otro número. Tipos y compilación del frontend en Docker aprobados. La compilación nativa de macOS falló por la firma del binario SWC instalado; la compilación en el contenedor completó correctamente. Migración aplicada en el entorno local y comprobación del proxy real aprobada. No se enviaron códigos reales ni se tramitó una plantilla ante Meta.

### Intento de configuración real · 13 de diciembre de 2026

La consulta autenticada a Meta completó correctamente y no encontró plantillas de categoría `AUTHENTICATION`, sin páginas adicionales. Se preparó [la definición de `maia_verificar_celular`](whatsapp-authentication-template.json), idioma `es_MX`, vencimiento de cinco minutos y TTL de 300 segundos, y se intentó crearla mediante `POST /message_templates`.

Meta rechazó el alta con HTTP 400, código `10`, subcódigo `2388185`, título `Cannot Create Message Template` y mensaje `This WhatsApp business account does not have permission to create message template`. No se creó ni quedó en revisión una plantilla. La lectura posterior de la cuenta devolvió `account_review_status=APPROVED` y `business_verification_status=not_verified`. La aprobación de la cuenta y la verificación empresarial son estados distintos. Estos datos no prueban por sí solos que la verificación sea el único requisito pendiente.

La consulta de permisos devolvió `whatsapp_business_management=granted` y `whatsapp_business_messaging=granted`. La creación queda bloqueada por Meta pese a esos permisos. Revisar verificación empresarial y elegibilidad de autenticación en el administrador de WhatsApp; después repetir el alta y comprobar aprobación antes de configurar el envío. Guillermo autorizó un celular de prueba en la conversación; no se conserva ese dato en el repositorio y todavía no se envió ningún código. Las plantillas comerciales de seguimiento conservan su revisión pendiente con Santiago.

Las secciones siguientes conservan el contexto histórico. Sus referencias a una etapa futura no sustituyen el inicio y el alcance acordados aquí.

Actualización del 20 de noviembre de 2026: el recorrido actual de registro, verificación por email y recuperación quedó incluido en la aceptación BETA del incremento 6. Siguen pendientes el rediseño completo de acceso durante captación y la verificación de posesión del celular. Las notas siguientes conservan su cronología; los bloqueos iniciales de correo local no describen el estado actual de Resend.

Solicitud de Guillermo, 7 de noviembre de 2026. Registrar para una etapa posterior; no implementar este alcance durante la validación actual de captación. No se asigna todavía un número de incremento ni una fecha.

## Problema

La creación de cuenta interrumpe el formulario de captación de una manera que Guillermo considera poco amigable. El flujo actual de registro y verificación no equivale a una solución completa de cuentas para clientes reales.

## Dos trabajos distintos

1. **Experiencia de captación:** rediseñar cuándo y cómo se pide crear cuenta o iniciar sesión, explicar su beneficio y conservar el avance, las fotos y el contexto. Registrar este ajuste también en las [mejoras transversales](../testing/mejoras-transversales.md).
2. **Cuentas completas:** diseñar e implementar todo el recorrido de registro, acceso y verificación real de email y celular, incluidos errores y recuperación. Guillermo pidió hacerlo correctamente y de forma completa en otra etapa.

## Alcance por definir para cuentas completas

- Registro, inicio y cierre de sesión, recuperación de contraseña y reanudación del trámite original.
- Entrega real de verificación por email y celular, selección de proveedores y configuración por entorno.
- Verificación de posesión del celular; confirmar que está bien escrito no equivale a verificarlo.
- Enlaces o códigos vencidos, incorrectos o ya utilizados; reenvío, esperas y límites de intentos.
- Email o teléfono ya registrados y cambio de datos de contacto, conservando autorización y privacidad.
- Comunicación clara de qué falta verificar y cómo resolver un bloqueo sin perder el formulario.
- Recorridos completos en móvil y escritorio, incluidos fallos del proveedor y cierre o recarga de la página.

Los puntos anteriores delimitan la revisión futura; sus mecanismos, reglas y proveedores todavía no están acordados. Mantener los requisitos actuales hasta autorizar su sustitución.

## Evidencia actual y criterio de cierre

Guillermo confirmó que pudo continuar tras abrir el mensaje de verificación guardado localmente. El correo no se entregó a su buzón: la instancia usa el backend de archivos de desarrollo. La verificación de celular todavía no existe; solo se confirma el número escrito.

El uso del correo local permite probar captación, pero no acredita el cierre del flujo de cuentas. La etapa futura requiere comprobar registro, entregas reales, verificación de ambos canales, recuperación y casos de error con los proveedores configurados.

## Ajustes dentro del incremento 6

Actualización del 15 de noviembre de 2026: Resend está activado y Guillermo confirmó recepción real del correo de registro. Por nueva solicitud, el email debe verificarse antes de acceder a Mis propiedades o al formulario con una cuenta iniciada. Se añadió la pantalla de espera con reenvío y cambio de cuenta, junto con el bloqueo correspondiente en API. La comprobación manual de todo el recorrido continúa pendiente; la verificación del celular y los demás mecanismos futuros conservan su alcance posterior.

En el trabajo nocturno se mejoró la explicación contextual del registro, el foco y la presentación móvil; se conserva el avance al volver al formulario. El enlace de aprobación abre la solicitud tras iniciar sesión y no se reutiliza al empezar una propiedad nueva. Hay opción de mostrar u ocultar contraseña. Se preparó Resend para los correos actuales de cuenta y captación, con activación externa todavía pendiente. Estos ajustes no completan la verificación de posesión del celular ni sustituyen el alcance futuro descrito arriba.
