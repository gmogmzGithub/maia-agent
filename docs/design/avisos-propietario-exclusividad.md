# Avisos al propietario y aceptación pendiente

13 de diciembre de 2026. Solicitud de Guillermo durante la repetición de captación: complementar el correo con WhatsApp y hacer evidente en Propietarios que hay una acción pendiente. Entrevista abierta; Q1–Q3 aprobadas por Guillermo, con reglas de entrega todavía por cerrar. No se autoriza una aceptación de contrato ni publicar el inmueble por diseñar los avisos.

## Estado comprobado

- «Casa con patio», solicitud `5a1c8c15-4665-4f96-a4e8-81bddbc5f0c6`, está aprobada por el equipo, pendiente de aceptación de exclusividad y sin publicar. Hay un correo con estado `delivered` y un aviso Telegram al asesor con estado `sent`.
- `datalayer/captures.py:request_acceptance` genera correo con copia inmutable del contrato y enlace a la solicitud; abrir el enlace no acepta el contrato.
- `worker/capture_delivery.py` contempla correo y Telegram. No implementa el aviso WhatsApp al propietario. El envío OTP existente es de autenticación, no una plantilla de exclusividad.
- `OwnerCapture.tsx` muestra el estado como texto secundario en una tarjeta. La pantalla inicial no destaca una acción de aceptación ni ofrece un botón específico. La tarjeta de teléfono verificado ocupa más espacio que el pendiente.
- El POC identifica la verificación del teléfono como simulada. El catálogo local contiene ocho plantillas, todas deshabilitadas y ninguna específica para exclusividad; no se ha consultado Meta en esta revisión. La entrega real requiere implementación y configuración propias, y no debe declararse por una simulación.

## Árbol de decisiones

1. Claridad de la acción pendiente: posición, mensaje, acceso directo al acuerdo y jerarquía del teléfono ya verificado.
2. Alcance de WhatsApp: hitos que notifican, destinatario y vínculo autorizado con la solicitud.
3. Recordatorios: uno inicial o repeticiones, frecuencia y condición de cese.
4. Según las respuestas: fallos independientes por canal, reenvíos sin duplicar, cambios de teléfono, renovación y varias propiedades pendientes.
5. Recorrido POC frente a entrega real: estados veraces, pruebas y requisitos externos.

## Ronda 1: Q1–Q3 aprobadas

- Banner de atención antes de la tarjeta de teléfono, tarjeta de inmueble destacada y botón «Revisar y aceptar exclusividad». El acuerdo exige lectura y aceptación explícitas. La información del teléfono ya verificado pasa a un formato compacto.
- Aviso al aprobar, con acción de revisar el acuerdo, y aviso al publicar realmente. La aceptación y la publicación permanecen separadas.
- Un aviso por hito, sin recordatorios periódicos inicialmente; consultar después la recuperación de entregas fallidas sin duplicar mensajes inciertos.

Referencias: [cuentas y verificación](cuentas-y-verificacion.md), [organización del código](../architecture/code-structure.md), [recorrido de captación](../testing/crm-navegacion-y-agenda.md).

## Siguiente frontera

- Q4: autorización específica de avisos WhatsApp, número vigente con evidencia real y tratamiento explícito de la simulación del POC.
- Q5: fallos independientes de correo/WhatsApp, estados veraces y recuperación de rechazos sin duplicar entregas inciertas.
- Q6: varias captaciones pendientes, prioridad visual y acceso individual a cada acuerdo.
- Q7: repetición, renovación y sustitución de avisos de versiones anteriores; retirar el pendiente al aceptar y no enviar invitaciones obsoletas.

Las recomendaciones de esta ronda no están aprobadas todavía. La implementación queda pendiente del cierre de la entrevista.

## Cierre de diseño: Q4–Q7 aprobadas

Guillermo corrigió Q4: WhatsApp es predeterminado, igual que el correo; no se añade una casilla de alta. En el POC puede simularse, dejando preparada la entrega real. Los envíos reales requieren evidencia vigente y real del celular y plantillas configuradas y aprobadas. Q5–Q7 quedan aprobadas sin cambios: resultados independientes por canal, sin reenvíos automáticos inciertos, varias propiedades con aceptación individual y avisos por hito/acuerdo sin duplicar por correcciones o republicación.

La entrevista queda cerrada y comienza la implementación. Si un aviso de publicación pierde vigencia antes de enviarse, se omite; una republicación bajo el mismo acuerdo no lo reactiva. Ningún aviso acepta el acuerdo ni publica por sí mismo.

## Habilitar entrega real

Las dos definiciones propuestas están en `whatsapp-avisos-propietario.json`. Sustituir `https://TU_DOMINIO` por el `PUBLIC_BASE_URL` vigente antes de tramitar su aprobación. Son avisos transaccionales propuestos como UTILITY, distintos del OTP y del seguimiento comercial; la clasificación y aprobación finales corresponden a Meta. Referencia: [plantillas de Meta](https://developers.facebook.com/docs/graph-api/reference/whats-app-business-account/message_templates).

Configurar los nombres aprobados en `WHATSAPP_OWNER_APPROVAL_TEMPLATE` y `WHATSAPP_OWNER_PUBLISHED_TEMPLATE`, y el idioma en `WHATSAPP_OWNER_LANGUAGE` (predeterminado `es_MX`). Sin nombres y aprobación local sincronizada no hay envíos reales. La sincronización existente en CRM valida un BODY con título y un botón URL exactamente asociado al dominio configurado; estos nombres quedan excluidos del seguimiento comercial. La habilitación es por configuración transaccional, no por la casilla de plantillas de seguimiento.

Desactivar el modo de simulación únicamente cuando se pueda comprobar posesión real del número. Las entregas simuladas nunca se convierten retrospectivamente en envíos reales. Cada intento real registra recibo y correlación por intento para aplicar eventos firmados de WhatsApp sin retroceder de Entregado/Leído a Enviado/Fallido. Un resultado incierto no se reintenta automáticamente.

La entrega real y las plantillas siguen pendientes de aceptación externa. No se crearon plantillas en Meta ni se enviaron mensajes reales durante la implementación.


## Ampliación solicitada: todos los cambios del inmueble

Guillermo exige avisar al propietario de todo tipo de actualización. Esta instrucción sustituye el alcance inicial limitado a aprobación y primera publicación por acuerdo. Una despublicación y posterior republicación son eventos nuevos; repetir la misma escritura sin cambiar el estado no duplica avisos.

Se incluyen recepción, correcciones de información, aceptación, solicitudes y resolución, cambio real de asesor, opinión de valor comunicada, retirada, renovación, vencimiento, reapertura, interés, contacto confirmado, solicitudes de cita, confirmaciones, reprogramaciones, cancelaciones, resultados, revisión de incidencias y cierre con sus correcciones, anulación o reversión. La aprobación/renovación del equipo conserva correo con PDF y WhatsApp.

Los eventos de captación pasan por una política central. Cada evento nuevo posterior al borrador recibe texto específico o un aviso general seguro, para evitar que una nueva clase de actualización quede omitida. Los borradores en edición, opiniones de valor aún privadas y reintentos de transporte no generan cambios comerciales nuevos. Un aviso nunca copia notas privadas, resúmenes internos, datos del prospecto ni errores de proveedores. Los cambios de negocio y sus entregas quedan en la misma transacción.

Los avisos generales conservan fecha y hechos del evento. Un evento posterior no borra su historial. Las invitaciones de aceptación y publicaciones que pierdan vigencia antes del envío se marcan omitidas para no presentar como vigente una acción caducada. La consulta del historial no envía mensajes. No se reenvían eventos antiguos automáticamente al desplegar.

La plantilla adicional `maia_propietario_actualizacion` está preparada en `whatsapp-avisos-propietario.json`: tres parámetros de cuerpo (inmueble, actualización pública y fecha) y botón al expediente del propietario. Configurar su nombre aprobado en `WHATSAPP_OWNER_UPDATE_TEMPLATE`; sincronizar el catálogo antes de activar entrega real. Queda excluida de plantillas de seguimiento comercial. El POC mantiene la simulación existente.

Propietarios muestra la última actualización, el historial completo y el resultado de correo/WhatsApp para cada evento. Se actualiza con la consulta automática existente, sin F5 después de cargar la nueva versión.
