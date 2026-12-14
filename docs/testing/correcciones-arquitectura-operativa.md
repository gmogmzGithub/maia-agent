# Correcciones de arquitectura operativa

## Hallazgos corregidos

1. **Pendiente operativo:** `capture_work` concentra acciones y clasificación. Bandeja, indicadores y Captación consumen esa decisión. La despublicación con autorización cancelada vuelve a mostrar publicación manual; los requisitos ausentes muestran revisión; la preparación automática no crea una acción humana de publicación. Renovaciones e incidencias aparecen en Por atender. Publicadas conserva sus fichas aunque también requieran atención.
2. **Aviso al propietario:** `capture_events.record_change` confirma historial y avisos juntos. El historial de ofertas deja de modificar retiradas o crear comunicaciones. La retirada se ejecuta expresamente en el comando comercial. `owner_notices` prepara también el acuerdo aprobado; el caller deja de coordinar ese orden. `deliveries` concentra deduplicación y cola, sin importar comandos de captación.
3. **Permisos:** `Access` concentra responsabilidad, asignación, colaboración, compradores vinculados y privilegios administrativos. El reconocimiento de capacidades HTTP conserva el rechazo predeterminado. Los comandos de inventario, prospectos y cierre usan la misma política. Se conserva el permiso del asesor original de una cita y se rechaza vincular compradores ajenos tanto desde HTTP como desde edición y corrección internas.

No cambia el esquema de datos, identificadores, contratos HTTP existentes ni permisos comerciales aprobados. Se conservan las entradas Python anteriores de entrega, acuerdo y revisión como imports compatibles cuando aún tienen callers. Los avisos siguen usando correo y WhatsApp con los modos de entrega existentes.

## Verificación

- Suite completa de backend: 456 pruebas pasaron, 2 omitidas.
- Casos nuevos: siete estados de publicación; coherencia entre bandeja, inventario y clasificación; historial sin retirada implícita; rollback de avisos; misma política en HTTP y comandos; cita reasignada; compradores ajenos; renovación e incidencias.
- La prueba de rollback de verificación telefónica ahora sustituye la preparación durable en `deliveries`, que es su nueva ubicación, conservando todas sus aserciones de atomicidad.
- Frontend: se añadió un caso de clasificación recibida del backend, incluida una ficha publicada que también requiere atención. Tipos y suite completa verificados.
- Comprobación de migraciones sin cambios y compilación del frontend dentro de su imagen.

Las pruebas usan registros aislados. No se publica, despublica ni reenvía ningún aviso de «Casa con patio» para comprobar estos cambios.
