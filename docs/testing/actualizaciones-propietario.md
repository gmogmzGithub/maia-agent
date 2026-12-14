# Avisos de todas las actualizaciones del propietario

La instrucción de Guillermo amplía los hitos de aprobación y publicación a cada actualización del expediente y actividad de su inmueble. El alcance vigente está en `docs/design/avisos-propietario-exclusividad.md`.

## Verificación automática

- Suite completa: 441 pruebas del backend pasaron, 2 omitidas. Después del aviso general para tipos nuevos y la normalización de orden temporal, pasaron 49 pruebas específicas de avisos y operación.
- Frontend: 105 pruebas pasaron, incluidos historial, simulación visible y actualización sin desmontar la pantalla. Verificación de tipos y compilación de las tres imágenes correctas.
- Sin migraciones nuevas.
- Casos principales: recepción, aceptación, publicación/despublicación/republicación, retirada solicitada y efectiva, corrección, rechazo, asignación, opinión de valor pública/privada, vencimiento, interés, resultado de visita, cierre y anulación.
- Cada evento genera correo y WhatsApp al propietario correspondiente; repetir su entrega o su origen no duplica el evento. Repetir una publicación ya vigente no envía otra; republicar después de despublicar sí genera un aviso nuevo.
- Las pruebas comprueban atomicidad con el cambio comercial, ausencia de notas privadas y datos del prospecto, rechazo de mensajes obsoletos y preservación de fecha/orden al cruzar medianoche o zonas horarias.
- El transporte real de la plantilla nueva se comprueba con respuestas HTTP ficticias. No se contacta a destinatarios reales durante estas pruebas.

## Estado real observado antes de desplegar

«Casa con patio» está publicada. Su aviso de publicación por correo figura delivered y el de WhatsApp simulated. No se reenvió ni se repitió la publicación.

## Pendientes externos

Registrar/aprobar la plantilla de actualización en Meta y configurar `WHATSAPP_OWNER_UPDATE_TEMPLATE` para entrega real. La prueba local mantiene WhatsApp simulado y muestra ese estado al propietario. La recepción física en el dispositivo queda pendiente.

## Comprobación después del despliegue

Backend, worker y frontend actualizados. Proxy real: creación y lectura de conversación correctas. En la sesión autenticada del propietario en `https://sandbox.elmenlabs.com/propietarios` se comprobó «Casa con patio · Publicada», la última actualización de publicación y «Ver todas las actualizaciones (2)». El historial existente conserva aprobación y publicación; ambos correos figuran entregados y ambos WhatsApp simulados. La consulta no reenvía mensajes.
