# Captación y publicación en navegador

La prueba abre sesiones independientes de propietario, administrador y otra
cuenta. Prepara el borrador, carga fotos sintéticas y lo envía mediante la API
pública a través del mismo proxy del sitio. Desde las pantallas reales, el
administrador revisa y aprueba, el propietario abre el acuerdo y lo acepta,
y el administrador publica. El borrador y las fotos se preparan por API para
concentrar este escenario en el traspaso entre roles.

Se comprueban la actualización del CRM sin recargar, el permiso de publicación
después de aceptar, la visibilidad pública y la protección de la dirección
privada. La segunda cuenta recibe 404 al consultar la solicitud y el PDF. El
worker procesa un correo archivado localmente y un WhatsApp simulado para el
hito de publicación.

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
