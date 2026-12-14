# Agilidad y pendientes de toda la operación

13 de diciembre de 2026. Entrevista solicitada por Guillermo con grill-with-docs. Objetivo explícito: rapidez y claridad en todos los recorridos, tanto para clientes como para brokers y administradores. Cada transición debe hacer visible qué sigue y evitar esperas o búsquedas innecesarias. Actualizar datos automáticamente no acredita por sí solo que el trabajo se entienda o resuelva.

## Hechos comprobados

- «Casa con patio» está aceptada y sin publicar. El expediente muestra «Lista para publicar», pero se agrupa en En proceso. Por atender cuenta otras condiciones y muestra cero; el trabajo de publicación se cuenta en Inventario, conforme al diseño anterior Q8. Esta separación ahora produce fricción observada.
- La entrega Telegram de aceptación #5 se creó el 13 de diciembre a las 17:18:12, inmediatamente después del evento accepted. Su estado es sent, sin error. El asesor y su chat están configurados; no hay trabajos pendientes o fallidos en la cola observada.
- En el transporte actual, sent significa que Telegram respondió ok con message_id. No acredita notificación del dispositivo ni lectura. El destinatario guardado coincide con el asesor actual, pero esa coincidencia tampoco acredita lectura.
- El transporte Telegram no guarda ese message_id ni provider y tampoco incrementa attempts. Falta trazabilidad de su intento.
- `captures.notify` usa el cuerpo genérico «Requiere revisión del equipo» incluso para «Exclusividad aceptada». No identifica con precisión la acción desbloqueada ni ofrece una acción específica en el mensaje.
- La pantalla muestra dos indicadores de actualización porque la página y Captación renderizan LiveStatus. El intervalo técnico ocupa espacio sin resolver la prioridad del siguiente paso.
- Actualmente broker y administrador no son permisos diferenciados: la autorización del CRM usa staff. La asignación al asesor es un dato comercial, no una restricción general de acceso por usuario.
- El acompañamiento posintención sigue pendiente de definición con Santiago; el registro de cierres no lo sustituye.

No se enviaron ni reintentaron mensajes, ni se publicaron inmuebles durante esta revisión.

## Mapa de cobertura

| Recorrido | Actor y siguiente acción actual | Punto que auditar |
| --- | --- | --- |
| Registro y acceso → borrador → envío | Propietario verifica y completa | Continuidad, requisitos claros y recuperación |
| Captación → revisión | Equipo revisa propietario, representación e inmueble | Aviso accionable, responsable y acceso directo |
| Aprobación → exclusividad | Propietario revisa y acepta expresamente | Pendiente visible y estados por canal |
| Aceptación → publicación | Staff publica con requisitos vigentes | Tarea oculta por agrupación, mensaje Telegram genérico y autorización final |
| Interés → contacto → atención | Prospecto y asesor asignado | Intención, asignación, seguimiento y espera humana distinguibles |
| Disponibilidad → cita → resultado | Cliente/equipo; Google confirma operación | Excepciones visibles sin fingir confirmación; resultado al terminar |
| Seguimiento | Maia ejecuta lo autorizado; equipo atiende excepciones | Credenciales, permisos, baja y plantillas; no mezclar avisos transaccionales |
| Cierre, renovaciones, retirada e incidencias | Equipo autorizado | Próxima acción, historial y permisos; separar trabajo comercial de fallos de proveedores |

## Árbol de decisiones

1. Estándar transversal de visibilidad: estado, siguiente acción, responsable, tiempo en espera y acceso directo. Determinar bandeja operativa y ubicación del trabajo dentro del expediente.
2. Automatización: qué transiciones técnicas se resuelven solas y qué decisiones requieren autorización humana. Primera decisión concreta: publicación después de aceptar exclusividad.
3. Notificación: destinatarios, contenido accionable, enlace al trabajo y resultado durable. Después: verificación del chat, fallos conocidos, incertidumbre, escalamiento y plazos según horario de atención.
4. Responsabilidades y permisos: distinguir broker/admin o conservar temporalmente staff; después concretar matriz sin introducir aprobaciones redundantes.
5. Auditoría por recorrido: caminos normales, varios inmuebles/personas, fallos, concurrencia y recuperación. Definir aceptación observable para cada actor y transición; registrar funciones aún no construidas por separado.

## Ronda 1 aprobada: Q1–Q4

Guillermo respondió «De acuerdo» a las cuatro recomendaciones:

- Próxima acción visible en todos los recorridos: qué falta, responsable, antigüedad y acceso directo; bandeja de pendientes y acción principal dentro del expediente; un indicador discreto de conexión.
- El equipo puede autorizar la publicación al aprobar la captación. Al aceptar el propietario se publica si la aprobación y los requisitos siguen vigentes. La aceptación permanece expresa y las excepciones vuelven al equipo. Esto sustituye la necesidad de un segundo clic para nuevas captaciones con autorización previa.
- Los avisos complementan el pendiente en CRM, explican el cambio y enlazan al trabajo. Aceptación del proveedor y lectura son estados distintos.
- El asesor gestiona sus asignaciones; el administrador supervisa todo, reasigna y resuelve excepciones, sin aprobar cada paso de nuevo.

La entrevista sigue abierta: faltan valores predeterminados, tratamiento de expedientes anteriores, matriz de permisos, asignación y excepciones de publicación. No se cambia código ni se publica «Casa con patio» por esta aprobación de diseño. El acompañamiento aún no construido se registra por separado.

## Ronda 2: Q5–Q8 aprobadas

Q5: acción predeterminada de aprobación/autorización y conservación de la decisión manual en expedientes anteriores.
Q6: acciones concretas de asesor y administrador; vinculación de cuentas existentes.
Q7: asignación inicial, responsable de respaldo y avisos cuando falta vinculación de Telegram.
Q8: requisitos que invalidan una autorización y tratamiento visible de fallos de publicación. Las esperas técnicas recuperables no deben exigir al usuario aprobar lo mismo otra vez.


Guillermo aprobó las recomendaciones de Q5–Q8:

- Acción principal «Aprobar y autorizar publicación», con alternativa «Solo aprobar». Los expedientes existentes conservan publicación manual hasta autorización explícita; «Casa con patio» no se publica retroactivamente.
- Asesor: revisión y aprobación de captaciones, autorización de publicación, atención a prospectos, gestión de citas y registro de cierres de sus asignaciones. Administrador: operación global, reasignación, equipo e integraciones. Se conserva su acceso actual.
- Asignación inicial al asesor predeterminado. Sin responsable o sin Telegram vinculado se muestra una incidencia al administrador; la notificación fallida no elimina el pendiente.
- Se detiene la publicación si cambian condiciones aprobadas, el acuerdo vence o se cancela, se retira el inmueble o falta un requisito. Se muestra motivo y resolución. Fallos técnicos seguros se recuperan sin otra aprobación; solo se anuncia publicación efectiva.

## Ronda 3 aprobada: Q9–Q12

Q9: alta individual de asesores y vínculo con su identidad autenticada, sin alta pública de roles privilegiados.
Q10: colaboración entre asesor del inmueble y asesor del prospecto; acceso comercial compartido y privacidad de expedientes; responsabilidad de citas y cierres cruzados.
Q11: prioridad de trabajo y distinción entre antigüedad visible y recordatorios automáticos. Estos últimos conservan su aplazamiento hasta definir horarios y plazos.
Q12: identidad del pendiente, deduplicación de avisos/canales y condición real de resolución.

El diseño anterior de administración de calendarios excluía usuarios por asesor (T11). Q4 y Q6 autorizan ahora diseñar esa separación; no se modifican permisos ni se crean usuarios antes de cerrar esta entrevista. La auditoría comprende todos los recorridos existentes y registra por separado el acompañamiento de compra/renta aún pendiente con Santiago.

Referencias: `docs/design/crm-navegacion-y-agenda.md`, `docs/design/avisos-propietario-exclusividad.md`, `docs/design/pendientes-antes-rc.md`, `backend/datalayer/crm_attention.py`, `backend/datalayer/captures.py`, `backend/worker/capture_delivery.py`.

Guillermo aprobó Q9–Q12 y cerró la entrevista:

- Cuentas individuales por invitación del administrador. Vincular identidad existente sin perder datos de propietario; conservar el administrador actual.
- Inventario comercial compartido; expedientes privados por asignación. Ambos asesores coordinan citas; confirma el cierre el asesor del inmueble o administrador.
- Priorizar bloqueos humanos, citas próximas y acciones listas; ordenar por antigüedad dentro de cada grupo. Recordatorios periódicos aplazados hasta definir horarios y plazos.
- Un pendiente por expediente y acción, independiente del número de avisos. Solo resolver la acción real cierra el pendiente.

Comienza la implementación. No se publica retroactivamente «Casa con patio».
