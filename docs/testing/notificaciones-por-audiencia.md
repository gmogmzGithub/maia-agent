# Notificaciones por audiencia y entrega compartida

13 de diciembre de 2026. Correcciones de los tres hallazgos de arquitectura solicitadas por Guillermo.

## Comportamiento

- Los cambios de captación seleccionan en una misma transacción los avisos correspondientes al propietario y al equipo. La publicación manual también avisa al equipo; la automática no genera un segundo Telegram del mismo evento.
- Propietario conserva correo y WhatsApp predeterminados, textos seguros y resultado independiente por canal. El equipo conserva Telegram con instrucciones internas y enlace al CRM. Los avisos nuevos declaran su audiencia; los históricos se interpretan sin reescribirlos.
- Los avisos de captación que todavía no se han enviado consultan al asesor vigente. Las invitaciones a una acción caducada se omiten. Los avisos de citas conservan los responsables de esa visita y su referencia privada.
- `DeliveryAttempt` comparte el ciclo durable entre las tablas existentes de avisos de captación y equipo. Telegram tiene un único transporte que comprueba chat privado antes de transmitir contenido. Los recibos adelantados no se sustituyen por el resultado tardío del envío.
- El mantenimiento convierte envíos interrumpidos durante más de diez minutos en resultado incierto, sin reenviarlos. La recuperación no altera entregas recientes ni confirmadas.
- Pendientes conserva los fallos independientes de avisos todavía pertinentes, aunque otro aviso posterior llegue al mismo destinatario. Incluye rebotes, spam y supresión de correo, sin permitir reenviarlos como un fallo transitorio.
- El asesor de una cita puede ver y reintentar su aviso desde Pendientes, aunque no pueda leer la conversación del prospecto. El enlace abre su cita; otro asesor no obtiene acceso. Los resultados inciertos no ofrecen reintento.
- El expediente muestra asunto, audiencia, canal y estado, distinguiendo WhatsApp de Telegram.

## Verificación

Las pruebas de `test_notification_architecture.py` cubren fanout e idempotencia por evento, publicación manual, rollback conjunto, fallo anterior seguido de éxito, estados de correo terminales, interrupción tras adquirir un envío, recibo adelantado, reasignación, alcance por asesor y comportamiento común de los dos recorridos Telegram antes/después de transmitir. La prueba de cita comprueba que el reintento no concede lectura de la conversación ajena.

El frontend comprueba que el reintento usa el identificador autorizado, enlaza a la cita, presenta el resultado de programación, muestra errores y no ofrece reenviar un aviso incierto.

No se añaden migraciones ni se cambia el contrato HTTP existente. Se mantienen modelos, tablas, identificadores y nombres de tareas. WhatsApp conversacional, seguimiento comercial, OTP e invitaciones conservan sus políticas particulares. No se envían mensajes reales ni se reproducen publicaciones para probar estas correcciones.

La simulación de WhatsApp del POC continúa. La aprobación/configuración de plantillas y la recepción física de WhatsApp real siguen pendientes de aceptación externa.

## Resultado automático

- Backend completo: 473 pruebas aprobadas, 2 omitidas.
- Frontend completo: 107 pruebas aprobadas, ninguna fallida.
- Verificación de tipos, Ruff y comprobación del diff correctas.
- Compilación de backend, worker y frontend correcta.
- `makemigrations --check --dry-run`: sin cambios detectados.
- La suite completa incluye las pruebas existentes de registro, recuperación de acceso y avisos que usan las rutas Python anteriores, conservadas como imports compatibles.

## Comprobación local después de actualizar

Backend, worker y frontend actualizados. El proxy real creó y consultó una conversación correctamente mediante el website. «Casa con patio» conserva estado `published`, publicación activa y los avisos existentes de publicación: correo `delivered`, WhatsApp `simulated`. El código desplegado carga `DeliveryAttempt` y distingue audiencias `owner` y `team`. No se repitió la publicación ni se reenviaron sus avisos.
