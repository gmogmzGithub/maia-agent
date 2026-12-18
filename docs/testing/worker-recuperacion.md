# Recuperación de avisos de captación tras caída del worker

Con Docker activo, ejecutar este comando desde la raíz.

```sh
bash scripts/test-worker-recovery.sh
```

El ensayo arranca un PostgreSQL 17 desechable en una red interna. Usa la cola,
las migraciones y el comando habitual del worker. El servidor SMTP simulado
vive fuera del proceso que se mata y registra cada transmisión y aceptación.
El lanzador elimina el proyecto de prueba al terminar. CI ejecuta el mismo
ensayo, aparte de la matriz simulada de 109 escenarios.

| Corte por `SIGKILL` | Cómo se alcanza | Resultado exigido tras reiniciar |
| --- | --- | --- |
| Después de tomar el trabajo y antes de reclamar la entrega | Un bloqueo de fila de PostgreSQL detiene al worker con el trabajo en `doing` y la entrega en `pending`. | El mismo trabajo se retoma. El proveedor recibe y acepta una vez. El CRM muestra `sent` con un intento. |
| Antes de que el proveedor acepte | El servidor recibe el mensaje completo y suspende el procesamiento antes de registrarlo como aceptado. | El CRM muestra `uncertain` con `interrupted_send`. El proveedor registra una transmisión y cero aceptaciones. |
| Después de que el proveedor acepte | El servidor registra la aceptación y retiene la respuesta SMTP. | El CRM muestra `uncertain` con `interrupted_send`. El proveedor registra una transmisión y una aceptación. |

La prueba exige que las dos entregas ambiguas aparezcan en el expediente sin
opción de reenvío y que el CRM rechace la acción directa de reintento. Mide
por separado el tiempo hasta registrar el worker nuevo y el tiempo desde ese
registro hasta comprobar la recuperación. El límite de Q11 es de tres minutos.

El primer ensayo falló tras 110 segundos con un trabajo aún `pending` y dos
entregas en `sending`. El mantenimiento periódico ahora detecta trabajos de
captación sin latido reciente. Registra la incertidumbre de una entrega
reclamada y devuelve el mismo trabajo a la cola en una transacción. Una
entrega `pending` sigue el flujo normal. El estado de entrega impide una nueva
transmisión cuando el intento ya quedó incierto o tiene un resultado final.

El 13 de diciembre de 2026 el reemplazo se registró en 0.51 segundos en la
corrida final. El ensayo comprobó los tres resultados a los 82.68 segundos de
disponibilidad (unos 83 segundos desde el corte), con el mismo identificador
de cola para cada trabajo. El proveedor registró una transmisión por caso. El intento anterior
a la aceptación registró cero aceptaciones y los otros dos, una cada uno.
El CRM rechazó los dos reenvíos solicitados con HTTP 422.

El caso TEAM-05 reprodujo además que un trabajo antiguo sin worker podía
marcar como incierto un reintento autorizado que ya tenía un worker activo.
La recuperación comprueba, bajo el bloqueo de la entrega, si otro trabajo
la está enviando con un latido vigente. La regresión comprueba que el
reintento conserva su recibo y que el trabajo antiguo se recupera después.

El corte operativo del despliegue y la aceptación con proveedores reales se
mantienen pendientes. Este ensayo cubre la tarea de entrega de captación. Los
trabajos de conversación, citas, seguimiento y otros procesos conservan sus
propias pruebas de recuperación.
