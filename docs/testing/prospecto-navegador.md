# Prospecto, confirmación de citas y atención humana en navegador

El escenario usa tres contextos de Chromium: el prospecto, su asesor asignado
y otro visitante. El prospecto filtra el catálogo, abre una ficha y expresa
interés antes de compartir su celular. El worker ejecuta el turno contra un
servidor de prueba que responde por el protocolo Messages de Anthropic.
El navegador usa el formulario real y un código simulado. Se comprueba que
el contacto aparece en el CRM sin habilitar seguimiento y que otra sesión
recibe 404 al consultar la conversación.

La solicitud de reserva se prueba mediante la API autenticada del CRM.
Sin confirmación expresa devuelve 422. Con confirmación y Calendar
desconectado devuelve 409, conserva el aviso al asesor y no crea citas.
Repetir el intento mantiene un solo aviso para la solicitud. La pausa y la
reanudación se realizan desde el CRM y el prospecto permanece en el mismo chat.

El recorrido reprodujo dos defectos. El navegador rechazaba la llamada al
temporizador con «Illegal invocation» después de guardar el interés. Los
temporizadores ahora se invocan desde el contexto global del navegador.
El chat inactivo también podía quedarse mostrando la pausa después de que el
asesor reanudara la atención. El chat visible ahora consulta el estado en reposo
con la misma política de actualización que usa el CRM.

Desde la raíz del repositorio:

```sh
bash scripts/test-capture-browser.sh prospect-visit.spec.ts
```

Sin argumentos el lanzador ejecuta también el recorrido de captación.
El laboratorio usa identidades sintéticas, una red interna para el backend
y el worker, y un modelo simulado que ejecuta las herramientas de contacto
y citas mediante el harness.

Con Calendar simulado y conectado, el prospecto consulta disponibilidad,
elige un horario y recibe el botón «Confirmar visita». Hasta pulsarlo, la
agenda y el registro de escrituras del proveedor permanecen vacíos.
Otra sesión recibe 404 y la confirmación sin consentimiento devuelve 409.
El escenario repite la confirmación válida y comprueba un solo registro en
el CRM y una sola escritura HTTP en el proveedor, con la misma cita y
los mismos horarios de la propuesta.

Para probar la recuperación, el proveedor simulado guarda el evento y
cierra la conexión antes de responder. El prospecto ve que la cita sigue en
verificación. La tarea periódica vuelve a encolar la operación, consulta
el ID original y confirma la cita. El escenario comprueba una sola
escritura HTTP, una sola cita en el CRM y la confirmación en pantalla sin F5.

El laboratorio usa un endpoint privado configurado en sus propios ajustes
de Django. La aplicación habitual mantiene su endpoint de Google Calendar.
La aceptación con una cuenta real sigue pendiente.
