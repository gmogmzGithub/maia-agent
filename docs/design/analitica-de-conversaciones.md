# Archivo y análisis de conversaciones

Guillermo aprobó el diseño y las [reglas de negocio](../adr/0006-archivo-de-conversaciones-y-metricas.md). Guillermo autorizó la implementación. La activación en cada entorno requiere configurar el bucket y validar la caducidad de las copias de respaldo.

## Del mensaje al tablero

1. Al guardar un mensaje, una acción del CRM o un cambio de asignación, la aplicación registra en la misma transacción una tarea con la identidad estable del hecho y su hora original. Las aperturas de ficha requieren un evento propio. La tarea referencia los datos de origen para evitar otra copia del texto.
2. El worker copia cada mensaje vigente a un objeto privado en Garage o S3. Una clave estable permite reintentar la copia y vencer cada mensaje por separado. El backend comprueba los permisos al consultar el archivo o abrir el hilo operativo.
3. El worker clasifica los temas de la consulta y el tipo de respuesta por tema. Distingue al asesor de Maia mediante el tipo de mensaje. Si falla la clasificación, el tablero muestra el estado pendiente y el worker reintenta. Una corrección administrativa prevalece sobre los reintentos y sustituye la contribución anterior al agregado.
4. El tablero consulta métricas en la base de datos. Cuenta consultas distintas, temas, tipos de respuesta, esperas y acciones vinculadas. Conserva la hora y el responsable de cada cambio durante la ventana de detalle. Mide por separado el retraso del archivo y del tablero desde el registro del hecho. Si supera cinco minutos, muestra hasta qué hora están actualizados los datos.

## Historial y vencimiento

La importación comparte las identidades y reglas del flujo en vivo. Repetirla evita duplicados mediante la identidad de origen. Una fecha de envío, una asignación anterior o un vínculo sin evidencia quedan como desconocidos. El informe indica desde cuándo existe cobertura para cada acción.

El texto histórico ya vencido solo se procesa para obtener las métricas disponibles antes de su eliminación. Para los mensajes vigentes se calcula la caducidad desde su fecha original. En ese instante, el backend impide su lectura en cualquier vista. La purga abarca el archivo, sus versiones, el texto del CRM y las copias de contenido en entregas, eventos y tareas. La restauración de una copia debe aplicar los vencimientos antes de habilitar lecturas. Antes de activar la política se debe verificar también la caducidad efectiva de las copias de respaldo.

Después del plazo, BI conserva conteos y distribuciones por periodo, canal, tema, respuesta y asesor cuando corresponda. Los agregados excluyen texto, datos de contacto e identificadores de personas atendidas, hilos y mensajes. Los registros comerciales de citas y cierres siguen su propio ciclo.

## Responsabilidades

El módulo de caducidad aplica la misma política a la visibilidad, la purga y la restauración. La escritura y el borrado toman el mismo bloqueo por hecho para evitar que un reintento reponga un objeto vencido. El módulo del archivo concentra las operaciones del adaptador S3.

La proyección reconstruye la secuencia del recorrido verificado a partir de los hechos disponibles. Una entrega de WhatsApp toma la hora de envío cuando está confirmada. Las correcciones administrativas y la incorporación tardía de hechos actualizan las atribuciones vigentes del mismo recorrido. El tablero lee los hechos y sus agregados en una sola consulta para conservar el conteo durante la compactación.

## Comprobaciones de aceptación

- Pausar Garage, atender un mensaje y reanudar el worker. El archivo debe recuperar una copia y el tablero contar una consulta.
- Corregir un tema y repetir la clasificación automática. El tablero debe conservar la corrección y contar la consulta una vez.
- Solicitar atención, asignar y reasignar antes de responder. La suma de los tramos sin asignar y asignados debe igualar la espera total. El asesor anterior debe perder el acceso al hilo.
- Importar dos veces un hilo con mensajes a ambos lados del vencimiento. Comprobar los conteos y verificar que solo los vigentes puedan leerse, también tras una restauración.

## Configuración y operación

- Aplicar las migraciones y habilitar la cola `maintenance`. El worker importa el historial por lotes y conserva el punto de avance de cada fuente. Importa conversaciones, cambios de captación, publicación, cierres y operaciones de citas a partir de sus registros disponibles.
- Crear un bucket privado para el archivo. En Garage indicar `CONVERSATION_ARCHIVE_ENDPOINT` y la región del servidor. En AWS dejar el endpoint vacío. Configurar `CONVERSATION_ARCHIVE_BUCKET` y las credenciales del backend y worker. El backend necesita leer el prefijo `conversations/`. El worker también necesita escribir y borrar objetos. Si el bucket admite versiones, activar `CONVERSATION_ARCHIVE_VERSIONED` y conceder los permisos de listado y borrado de versiones.
- El CRM ofrece **Analítica** y muestra el registro pendiente más antiguo del tablero o del archivo. El catálogo inicial clasifica por reglas de texto y los administradores pueden corregir sus etiquetas. Los resultados comerciales provienen de los cambios registrados. Las citas llevan la conversación y la solicitud vinculadas por la operación de agenda.
- Verificar en cada entorno el acceso privado, el objetivo de cinco minutos y la política de copias de respaldo antes de activar `CONVERSATION_RETENTION_ENABLED`. La política del bucket debe respetar el plazo contado desde el mensaje. Un TTL contado desde la carga no es suficiente para importaciones históricas.
- Para restaurar, aislar el backend y el worker, restaurar la base y el bucket en recursos propios y ejecutar `python manage.py apply_conversation_retention` con la retención habilitada. Abrir el acceso cuando el comando termine y se verifique la caducidad de las copias de respaldo. El CRM y el archivo filtran cada lectura por su fecha de vencimiento.
