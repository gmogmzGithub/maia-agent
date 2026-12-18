# Captación y publicación en navegador

La prueba abre contextos independientes de propietario, administrador, asesor
asignado y otra cuenta. Prepara el borrador, carga fotos sintéticas y lo envía mediante la API
pública a través del mismo proxy del sitio. Desde las pantallas reales, el
administrador revisa y aprueba, el propietario abre el acuerdo y lo acepta,
y el administrador publica. El borrador y las fotos se preparan por API para
concentrar este escenario en el traspaso entre roles.

Después de **Solo aprobar**, el propietario abre el acuerdo y acepta en su
sesión. En el CRM aparece **Lista para publicar** en **Por atender** dentro de
tres segundos y sin recargar. El enlace directo abre el expediente como asesor
asignado. Otra cuenta propietaria recibe 404 al consultar la solicitud y el PDF,
y un asesor sin asignación recibe 403 al consultar el expediente del CRM.

Se comprueba un solo aviso de Telegram preparado para la aceptación. El
laboratorio lo deja bloqueado por falta de configuración de Telegram. Publicar
hace aparecer la ficha en el catálogo de venta sin exponer la dirección
privada. En el historial de avisos, el worker conserva el correo archivado
localmente y el WhatsApp simulado para ese hito. La [recepción real de Telegram
y correo](../design/pendientes-antes-rc.md#recorrido-real-de-captación-en-pausa)
sigue en pausa.

Para R04-03, el navegador conserva en pantalla la primera versión del acuerdo
mientras el CRM corrige y vuelve a aprobar el precio. Al aceptar la versión
anterior, el servidor devuelve HTTP 422. El expediente sigue aprobado sin
contrato aceptado, aviso de aceptación ni ficha pública. Al volver a consultar
en vivo, el propietario ve el precio corregido y tiene que marcar de nuevo la
casilla antes de aceptar. El recorrido termina publicando la versión vigente.

La prueba de cuenta registra un propietario sintético y abre el correo de
verificación en dos sesiones. La sesión anónima pide iniciar sesión y la
sesión propietaria verifica la cuenta. La sesión separada solicita y usa el
enlace de recuperación. Se comprueba que un segundo uso del enlace falla,
que la contraseña anterior se rechaza, que la sesión previamente autenticada
pierde el acceso y que la contraseña nueva permite volver a Mis propiedades.
El worker archiva ambos correos en el laboratorio. Quedan pendientes la
recepción en un buzón real y el cambio de celular.

El recorrido de formulario empieza en **Subir mi propiedad**. En Chromium se
guardaron cuatro borradores con fotos, una casa en preventa, un local comercial
en renta, una nave industrial y un rancho en venta. Los cuatro usaron dirección
convencional capturada a mano. Tras salir y volver a entrar en otro contexto,
se recuperaron los campos y las fotos. La otra cuenta recibió HTTP 404 al
solicitar el archivo de cada borrador. La casa no pudo avanzar con cuatro fotos.
Tras añadir la quinta, se completaron comodidades, conservación y contacto,
y el expediente llegó a revisión conservando la preventa.

En R03-02, dos sesiones abrieron la misma revisión. Una guardó el precio y
la otra intentó guardar otro precio y una descripción. El servidor rechazó
el segundo guardado con HTTP 422 y conservó la primera revisión guardada.
La segunda sesión recuperó sus cambios al recargar y volvió a recibir 422
al intentar guardarlos. Tras usar **Actualizar**, pudo volver a aplicar la
descripción sobre la revisión vigente y conservar el precio confirmado.

Quedan la variante rural por referencia con pin, los planos PDF, los archivos
grandes y las pruebas de dispositivos físicos. Para repetir ambos recorridos, ejecutar
`bash scripts/test-capture-browser.sh owner-draft.spec.ts`.

Desde la raíz del proyecto, con Docker activo y las dependencias del frontend
instaladas, prepara Chromium y ejecuta el recorrido:

```sh
(cd frontend && pnpm exec playwright install chromium)
bash scripts/test-capture-browser.sh
```

Se usa el puerto local 13000 y un proyecto de Docker separado con su propia base
y archivos temporales. PostgreSQL, Django y el worker quedan en una red interna.
El frontend expone el proxy local y las páginas de prueba bloquean las solicitudes
del navegador a otros orígenes. El lanzador elimina los recursos de su proyecto
al terminar. Las trazas de fallo quedan en `frontend/test-results/`.

El escenario mide una transición con un límite de tres segundos en el laboratorio.
La prueba de p99 bajo carga, la captura desde el primer campo del formulario y
la aceptación en dispositivos físicos conservan su propia evidencia pendiente.
