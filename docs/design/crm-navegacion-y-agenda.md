# Claridad del CRM y calendario de citas

13 de diciembre de 2026. Las rondas Q1–Q18 y la maqueta documentan el diseño. El 13 de diciembre Guillermo pidió implementar el código y ver el diseño nuevo en `/crm`; esa petición autoriza la integración. La aceptación manual del resultado sigue pendiente.

## Problema y solicitud

Guillermo no encontró una solicitud recién enviada porque consultó Propiedades en lugar de Captación. Los nombres y la navegación no explican con claridad qué contiene cada sección. Pide un mejor diseño para las secciones, badges y un calendario de citas con vistas de mes, semana y día, de interacción familiar a Apple Calendar o Google Calendar.

La referencia visual a esos calendarios no implica importar todos sus eventos ni ampliar permisos. «Slot» puede significar cita, celda del calendario o hueco disponible: hay que distinguirlos antes de fijar el diseño.

## Hechos comprobados

| Sección actual | Contenido y límites |
| --- | --- |
| Propiedades | Inventario de ofertas publicadas o no, creadas directamente, importadas o incorporadas al aprobar una captación. No contiene automáticamente cada solicitud recién enviada. |
| Captación | Solicitudes y su expediente de revisión, representación, exclusividad y publicación. Excluye borradores del propietario. Incluye Por revisar, En proceso, Publicadas y Todas. |
| Citas | Lista de visitas con propiedad, prospecto, asesor, inicio, fin y estado. Actualmente agrupa consulta, creación y configuración de horarios/reglas; no ofrece calendario visual ni vistas por período. |

Al enviar una solicitud no se crea una ficha de inventario. La aprobación crea o actualiza esa ficha, inicialmente sin publicar. Aceptar exclusividad y publicar son pasos posteriores. Una captación aprobada puede figurar en ambas secciones: el expediente y la oferta corresponden al mismo inmueble.

Las visitas registradas y los horarios disponibles son conceptos distintos. La integración existente consulta ocupación y gestiona eventos propios de Maia; no incorpora los detalles de todos los compromisos privados del asesor. Los resultados desconocidos y cambios externos conservan su revisión actual. El rediseño debe mostrar esos estados sin presentar una cita pendiente como confirmada.

Referencias: `CONTEXT.md`, `backend/datalayer/captures.py`, `backend/api/capture.py`, `frontend/src/crm/pages/Inventory.tsx`, `frontend/src/crm/components/Captures.tsx`, `frontend/src/crm/components/Appointments.tsx`, `docs/design/tercer-incremento-citas.md`.

## Árbol de decisiones

1. Claridad y navegación del CRM.
   - Alcance: tres secciones principales o las seis secciones existentes.
   - Nombres y explicación de contenidos.
   - Significado de los badges.
   - Después: reglas de conteo, ceros, urgencia, actualización y destino al pulsar cada indicador.
2. Calendario de citas.
   - Contenido: visitas actuales o nuevos tipos de compromisos.
   - Representación de citas frente a horarios disponibles.
   - Alcance de interacción: consulta o gestión desde el calendario.
   - Después: vistas iniciales por dispositivo, filtros por asesor/estado, tarjetas, acciones, superposiciones y estados sin citas.
3. Cierre del diseño.
   - Ejemplos con datos de prueba y recorridos de móvil/escritorio.
   - Confirmación de entendimiento compartido antes de implementar.

## Ronda 1: decisiones aprobadas

Guillermo respondió «De acuerdo» a las seis recomendaciones. Se aprueba el alcance de diseño siguiente; todavía falta cerrar las decisiones dependientes y confirmar el diseño completo antes de implementar.

| Pregunta | Acuerdo |
| --- | --- |
| Q1. Alcance del rediseño | Estructura común para las seis secciones; detalle inicial de Inventario, Solicitudes y Citas. |
| Q2. Nombres | Inventario y Solicitudes de captación, con una explicación breve del contenido y enlaces entre expediente y ficha. |
| Q3. Significado de los badges | Trabajo que requiere atención; totales en el encabezado de cada sección. Fórmulas concretadas en Q8. |
| Q4. Contenido del calendario | Citas de visita actuales. Nuevos tipos de compromiso quedarían como una ampliación explícita. |
| Q5. Representación del calendario | Mes con resumen de citas por día; semana y día con citas situadas en su hora. Los huecos libres no se presentan como citas o reservas disponibles. |
| Q6. Acciones del calendario | Consultar detalle y acceder a crear, reprogramar y cancelar mediante los flujos de confirmación existentes. Q12 excluye arrastrar para cambiar horarios en esta primera versión. |

El glosario conserva la distinción entre Cita y Horario disponible. No se crea un ADR para elecciones visuales reversibles.

## Ronda 2: decisiones aprobadas

Guillermo respondió «De acuerdo» a Q7–Q12, incluidos los criterios de conteo y las recomendaciones de interacción. Los apartados siguientes registran esos acuerdos.

No existe todavía un estado global «pendiente» ni «no leído». Una ficha sin publicar, una cita futura o un asesor sin conexión voluntaria no constituyen por sí solos trabajo pendiente. Los badges se definirán por acciones concretas, sin contar únicamente lo cargado en pantalla.

### Q7. Navegación común

Acuerdo: barra lateral en escritorio y menú compacto en móvil; nombre, icono y badge de atención. Cada pantalla abre con título, descripción de una línea, total y acción principal. El calendario conserva el espacio central para su contenido.

### Q8. Conteos de atención

| Sección | Conteo aprobado |
| --- | --- |
| Inventario | Fichas procedentes de captación con exclusividad aceptada y requisitos vigentes para publicar, aún sin publicar. No contar toda ficha no publicada. |
| Solicitudes de captación | Solicitudes recibidas por revisar o con petición posterior del propietario pendiente de resolver; una por expediente, aunque coincidan ambas condiciones. No contar la mera espera de aceptación del propietario. |
| Prospectos | Conversaciones con solicitud explícita de atención humana pendiente, incluidas las que aún no tienen celular. El badge expresa solicitudes de atención, no cantidad total de personas. |
| Asesores | Autorizaciones de Google pendientes de confirmar por el equipo. No contar automáticamente a todo asesor que no conectó Google o Telegram. |
| Citas | Citas que requieren revisión y citas confirmadas cuyo horario completo ya terminó sin registrar Realizada o No asistió; una por cita. Procesando o verificando automáticamente no implica otra tarea humana. |
| EasyBroker | Fichas importadas que requieren revisión humana, una por ficha. Las conexiones con fallos se señalan con un indicador de advertencia separado para no sumar fichas y cuentas como si fueran la misma unidad. |

La misma tarea de publicar una captación aceptada se cuenta en Inventario; revisar su solicitud se cuenta en Solicitudes. Las vistas mantienen enlaces al mismo expediente y ficha, sin crear duplicados. Para Prospectos existe `human_requested` y se cierra al registrar la respuesta del asesor al prospecto. Pasar a En atención conserva la solicitud pendiente. Para Citas existen resultados y revisión; se aprueba considerar pendiente una cita confirmada cuyo horario completo terminó sin registrar resultado. Ningún badge implica un estado de «no leído».

### Q9. Comportamiento de los indicadores

Acuerdo: ocultar el badge cuando vale cero; al pulsarlo abrir la lista filtrada de pendientes con una explicación del conteo. Actualizar tras resolver una acción. Ante un fallo de lectura mostrar indisponibilidad, sin presentar cero como dato confirmado. Los totales permanecen en los encabezados. No sumar indiscriminadamente todos los badges como un total de inmuebles o personas.

### Q10. Apertura del calendario

Acuerdo: Semana en escritorio y Día en móvil durante el primer acceso; recordar la última vista elegida por el usuario. Conservar Mes, Semana y Día, controles Hoy/anterior/siguiente, selector de fecha y semana desde lunes. Conservar la hora de Guadalajara, `America/Mexico_City`, indicada en pantalla. El calendario del equipo muestra todos los asesores inicialmente y permite filtrar por asesor y estado, sin cambiar los permisos vigentes.

### Q11. Presentación de las citas

Acuerdo: tarjeta breve con hora, inmueble y asesor; estado visible como texto e icono. Color del asesor para distinguir agendas, sin depender únicamente del color para identificar estados. Confirmadas, pendientes y en revisión se distinguen; canceladas disponibles mediante filtro y ocultas en la vista inicial. Al abrir la cita, un panel presenta prospecto, duración, dirección autorizada, estado y acciones existentes. No se incorporan detalles privados de otros eventos de Google.

### Q12. Interacción inicial

Acuerdo: pulsar una cita abre su detalle; pulsar un día del mes abre ese Día. Crear cita desde el botón principal, con búsqueda de propiedad/prospecto y comprobación real de disponibilidad. Reprogramar y cancelar pasan por confirmación y conservan el estado pendiente mientras Google no confirme. La primera versión no cambia horarios al arrastrar tarjetas. Los huecos vacíos no se etiquetan como disponibles para reservar.

## Ronda 3: decisiones aprobadas

Guillermo respondió «De acuerdo» a Q13–Q18. Se autoriza preparar la maqueta con datos ficticios para su revisión, antes de confirmar el diseño completo e iniciar implementación.

Esta ronda cierra las pantallas iniciales de Inventario, Solicitudes y Citas. Los demás apartados reciben la navegación e indicadores comunes acordados; sus recorridos interiores no se declaran rediseñados por inferencia.

### Q13. Pantalla de Inventario

Acuerdo: tabla en escritorio y tarjetas en móvil. Cada ficha muestra inmueble/referencia/zona, operación, precio, estado comercial, publicación, origen y acción pertinente. Conservar búsqueda y filtros por operación, municipio, tipo y publicación; añadir acceso directo a Listas para publicar. Las vendidas, rentadas y retiradas permanecen consultables mediante estado e historial. La acción de publicar sigue sus comprobaciones actuales; aparecer en Inventario no equivale a estar publicada.

### Q14. Pantalla de Solicitudes de captación

Acuerdo: bandeja de expedientes con lista y detalle en escritorio; lista que abre detalle completo en móvil. Grupos Por atender, En proceso, Publicadas y Todas. Por atender reúne los mismos casos del badge aprobado, una vez por expediente. La tarjeta muestra inmueble, propietario, recepción, estado y siguiente acción. El detalle separa Datos y fotos, Revisión, Exclusividad e Historial; conservar las acciones y condiciones comerciales existentes.

### Q15. Relación entre expediente e inventario

Acuerdo: enlaces Ver solicitud y Ver ficha de inventario cuando exista la relación. Mostrar por separado estado de revisión/exclusividad, estado comercial y estado de publicación. Una solicitud aprobada no se presenta como publicada ni desaparece de la bandeja; los enlaces no crean otra ficha. El acceso desde un pendiente conserva una explicación de por qué requiere atención.

### Q16. Días saturados y citas simultáneas

Acuerdo: en Mes mostrar hasta tres citas resumidas por día y un enlace +N más que abre Día. En Semana/Día las citas simultáneas se disponen en paralelo, sin taparse; coincidir entre asesores diferentes no se presenta automáticamente como un conflicto. No recortar citas por quedar fuera del horario visible inicial. Un día sin citas muestra Sin citas; un filtro sin resultados ofrece Limpiar filtros, conservando la fecha.

### Q17. Continuidad y errores

Acuerdo: conservar búsqueda, filtros, fecha/vista y selección al abrir un detalle y volver. Advertir al salir de una edición sin guardar. Mostrar carga y fallos de consulta dentro de su sección, con reintento; reservar confirmaciones para acciones con consecuencias. Una escritura confirmada permanece confirmada aunque falle la actualización de la lista. Citas en proceso de creación o modificación conservan una etiqueta explícita de pendiente hasta conocer el resultado; no presentar éxito por solo iniciar la petición.

### Q18. Dirección visual

Acuerdo: conservar la identidad Maia, superficies claras, verde como color principal, tipografía legible y jerarquía consistente. Badges de atención discretos, ámbar para pendiente/advertencia y rojo para fallos que impiden operar; significado siempre acompañado de texto o icono. Estados diferentes no dependen solo del color. Después de aprobar esta ronda se prepara una maqueta navegable con datos ficticios para revisar las tres pantallas y su adaptación móvil, antes de confirmar el diseño completo y autorizar implementación.
