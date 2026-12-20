# Operación continua de Maia en esta Mac

Configurado el 16 de noviembre de 2026 para el piloto BETA. No sustituye el respaldo externo ni prepara por sí solo producción.

## Origen público actual

El 19 de diciembre de 2026 se trasladó `sandbox.elmenlabs.com` a esta Mac usando el túnel existente `maia-sandbox`. El conector anterior se retiró y Cloudflare confirmó un solo conector activo. La verificación pública comprobó la redirección de HTTP a HTTPS, la salud del sitio y que una conversación creada por el dominio público quedó guardada en PostgreSQL local. Los datos de la instancia anterior siguen en su equipo.

Al iniciar sesión, `launchd` abre OrbStack, mantiene despierta la Mac y arranca `cloudflared`. Para comprobar el origen después de un reinicio:

```sh
docker --context orbstack compose -f compose.yaml -f compose.mac.yaml ps
cloudflared tunnel info maia-sandbox
curl -fsS https://sandbox.elmenlabs.com/api/health
```

## Estado instalado

- Mac conectada a corriente. `local.maia.awake` mantiene `caffeinate -is`: evita suspensión por inactividad y solicita evitar suspensión del sistema con corriente. La pantalla puede apagarse y la sesión puede bloquearse.
- OrbStack es el motor Docker de esta Mac. `local.maia.engine` abre OrbStack en segundo plano al iniciar sesión. Su proceso lanzador termina con código 0 después de abrir la aplicación; no es un fallo.
- PostgreSQL, backend, worker, web y Garage tienen `restart: unless-stopped`. Garage conserva los videos en el volumen local `video_data` y solo es accesible desde la red interna de Compose. Una detención manual se respeta.
- `local.maia.tunnel` mantiene `cloudflared` con el túnel `maia-sandbox` y la configuración local existente. macOS reinicia el proceso si termina. Se retiró el proceso manual anterior.
- Los tres servicios se instalan en `~/Library/LaunchAgents/`. Sus logs están en `~/Library/Logs/Maia/`. No contienen claves añadidas por el instalador.

Instalación repetible, desde la raíz del proyecto:

```sh
python3 scripts/setup-always-on-macos.py
```

No lee ni modifica `.env`, no recrea contenedores, no cambia proveedores ni envía mensajes. Requiere que existan los contenedores de Maia. Conserva los archivos de Compose de Resend y Google al actualizar la plataforma.

Para preparar otra Mac antes de conectar el túnel, inicia los cuatro contenedores y ejecuta el instalador en modo local. Si el nombre público ya sirve otra instalación, primero identifica qué equipo lo atiende y qué datos se deben conservar.

```sh
docker --context orbstack compose up -d --build --wait
python3 scripts/setup-always-on-macos.py --local-only
```

Tras reiniciar la Mac, inicia sesión. Para levantar los servicios si se detuvieron manualmente o comprobar su estado desde la raíz del proyecto:

```sh
docker --context orbstack compose -f compose.yaml -f compose.mac.yaml start --wait
docker --context orbstack compose -f compose.yaml -f compose.mac.yaml ps
curl -fsS http://127.0.0.1:3000/api/health
```

Para reconstruir la instancia de esta Mac, conserva `.local/maia-public.env`, `.local/maia-video.env`, `.local/maia-garage.env` y `.local/maia-garage.toml`. Usa ambos archivos de Compose desde la raíz del proyecto.

```sh
docker --context orbstack compose -f compose.yaml -f compose.mac.yaml up -d --build --wait
```

Si existe `.local/resend.env`, `compose.mac.yaml` lo carga en el backend y el worker. Después de agregarlo a esta Mac, ejecuta el mismo comando para activar el correo y comprueba `python manage.py capture_mail_status` en el backend. Mientras el proveedor sea local, los correos se archivan en el volumen privado de Maia.

## Despliegue de solo la web del sandbox

Selecciona la revisión que contiene el cambio web aprobado. El comando construye el frontend de esa revisión, comprueba una instancia temporal por loopback y reemplaza únicamente el contenedor web. Después comprueba la portada, la salud y el inventario a través del dominio público. Si falla, repone la imagen anterior.

```sh
python3 scripts/deploy-sandbox-web.py build <revisión>
python3 scripts/deploy-sandbox-web.py apply <revisión>
python3 scripts/deploy-sandbox-web.py status
python3 scripts/deploy-sandbox-web.py rollback
```

`build` solo construye la imagen. `apply` usa `compose.web-release.yaml` y guarda la revisión, la imagen activa y la anterior en `~/.local/state/maia-sandbox/web-release.json`. Si el proceso se interrumpe, `status` muestra la imagen instalada y el cambio pendiente. `rollback` recupera la última imagen confirmada antes de ese cambio. El comando de actualización completa de Compose puede volver a construir la web a partir del árbol local, así que usa la ruta de despliegue parcial para preservar el alcance de una revisión seleccionada.

## Condiciones para mantener el piloto disponible

Mantener corriente e Internet, OrbStack abierto y la sesión iniciada. El equipo reporta batería interna: si es el portátil, dejar la tapa abierta. No elegir Suspender, cerrar sesión ni detener OrbStack durante el piloto. Bloquear la pantalla sí es compatible con esta configuración.

Los agentes arrancan **al iniciar sesión**, no antes de desbloquear la Mac. Después de un reinicio o corte de corriente hay que desbloquear e iniciar sesión. No se activó inicio de sesión automático ni se reinició el equipo para comprobarlo. `caffeinate` no garantiza disponibilidad con tapa cerrada, apagado o suspensión forzada. La caída de Internet interrumpe el acceso público hasta que se recupere la conexión del túnel.

El token de Meta se renovó el 16 de noviembre; no se comprobó su duración. La disponibilidad de la Mac no evita que caduquen credenciales externas.

## Verificación realizada

- Instalador: sintaxis válida, archivos plist aceptados por `plutil` y segunda ejecución sin reinstalar servicios activos.
- macOS confirmó `PreventSystemSleep=1` y `PreventUserIdleSystemSleep=1`, asociados a `caffeinate`.
- Los cuatro contenedores quedaron en ejecución con `unless-stopped`.
- Al terminar el proceso del túnel, macOS creó otro PID automáticamente. La dirección pública recuperó `/api/health` con HTTP 200 y `{"ok": true}`. Hubo una interrupción transitoria durante la reconexión; no se promete recuperación instantánea.
- Una detención explícita desde Docker se respetó y se volvió a iniciar la web. Después se terminó el proceso principal desde dentro del contenedor: Docker lo reinició automáticamente, con `RestartCount=1` y estado `running`. La salud local y pública respondió HTTP 200.
- El proxy real pasó `backend/scripts/check_web_routes.py` después de la recuperación: creación y lectura de conversación correctas. El arranque tras reiniciar la Mac queda sin prueba física.

Comprobaciones de solo lectura:

```sh
docker compose ps
launchctl print gui/501/local.maia.tunnel
launchctl print gui/501/local.maia.awake
pmset -g assertions
curl --http1.1 -fsS https://sandbox.elmenlabs.com/api/health
```

Para volver a permitir suspensión por inactividad, descargar `local.maia.awake` con `launchctl bootout gui/501/local.maia.awake`; eliminar su plist si tampoco debe iniciarse en el próximo acceso. La configuración global de energía de macOS no se modificó.

Referencias: [reinicio de contenedores](https://docs.docker.com/engine/containers/start-containers-automatically/), [agentes de Cloudflare en macOS](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/as-a-service/macos/), [OrbStack por línea de comandos](https://docs.orbstack.dev/headless). Las opciones de suspensión se contrastaron con `man caffeinate` en esta Mac.
