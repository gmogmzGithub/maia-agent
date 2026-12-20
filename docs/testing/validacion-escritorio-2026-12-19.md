# Validación de escritorio e inventario del laboratorio

19 de diciembre de 2026. Laboratorio privado con base y archivos separados, sobre `3d20a46` y los cambios locales de interfaz móvil. Correo archivado, Calendar, WhatsApp y modelo simulados. Las pruebas con celulares físicos quedaron en pausa.

## Inventario

- Se leyó cada uno de los 84 archivos `ficha.txt` de `House-Pictures`, incluidos los de 20 unidades de Coto Lomas de la Bruma y Torre Umbral del Fresno. Sus dos fichas generales de desarrollo sirven de referencia para las unidades.
- El catálogo contiene 84 propiedades disponibles, 55 en venta y 29 en renta. Hay siete preventas, cinco fichas en USD y 27 fichas con al menos tres recámaras confirmadas. La API devolvió el mismo conjunto en la paginación completa y en cada filtro contrastado.
- Se recuperaron por HTTPS 464 fotos, 26 planos y 26 videos con las mismas huellas SHA-256 que los archivos de origen. En las 82 fichas de carga directa, el detalle conservó título, descripción, precio, moneda, municipio, colonia, operación, tipo y fotos. La dirección exacta quedó en los datos privados de esas fichas.
- Casa con jardín y Departamento en Arcos conservaron sus expedientes, acuerdos y archivos del recorrido físico. Sus materiales originales también quedaron disponibles en el laboratorio.
- El sitemap incluyó las 84 fichas. Las 84 entregaron título, fotos y enlace de contacto en el HTML inicial. Un cliente MCP leyó las dos herramientas y corroboró con la API las dos casas en venta en Zapopan con tres o más recámaras confirmadas.

Después de estos recorridos se reescribieron las 84 descripciones a partir de sus archivos `ficha.txt`. El archivo versionado vincula cada texto con la carpeta relativa a `House-Pictures`. La API pública del laboratorio devolvió los 84 textos actualizados. Se revisaron en el navegador Casa con patio, Bodega con oficina, Departamento amueblado en Marina y una unidad de cada desarrollo. [Descripciones del inventario de prueba](descripciones-inventario-laboratorio.json)

## Recorridos con sesiones independientes

- En Chromium y WebKit de escritorio se comprobó el inventario de 84 fichas, la carga de páginas adicionales y los filtros de USD y preventa. El CRM confirmó los mismos 84 registros publicados.
- Una sesión de prospecto y otra de administración por navegador comprobaron alta de contacto con código simulado, seguimiento desmarcado y acceso denegado a la conversación desde una tercera sesión. En cada navegador se confirmó una visita en Casa con patio y el CRM mostró la misma cita. Calendar simulado registró dos creaciones para las dos visitas, sin duplicados.
- En WebKit, una cuenta propietaria de prueba se registró, abrió el enlace archivado en una pestaña de su misma sesión y guardó un borrador con una foto de prueba. Otra sesión del mismo usuario recuperó la descripción y la foto. Una sesión ajena recibió la indicación de iniciar sesión con la cuenta del enlace.

## Controles del laboratorio aislado

- El ensayo de recuperación del worker recuperó la tarea y mostró su resultado en 62 s desde que el reemplazo estuvo disponible. El proveedor simulado registró cero envíos duplicados.
- Chromium y WebKit aprobaron 27 pruebas de escritorio cada uno. En cada navegador se omitió el caso específico de iPhone. El ensayo incluyó la recuperación de una cita sin duplicados y los cambios y la cancelación cuando Calendar pierde la respuesta.
- El backend aprobó 1 264 pruebas con dos omisiones del modelo real, 137/137 escenarios y 135/135 críticos. El control de evidencia pasó con 96,10 % de líneas y 91,06 % de ramas. Ruff y la comprobación de migraciones también pasaron.
- El frontend aprobó sus 108 pruebas unitarias y la comprobación de tipos.
