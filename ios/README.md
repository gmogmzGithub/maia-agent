# Maia para iPhone

Maia abre [su entrada para iPhone](https://sandbox.elmenlabs.com/iOS) en una vista web de iOS. El navegador entra por [la portada pública](https://sandbox.elmenlabs.com/). Las dos entradas reutilizan el chat, inventario, fichas, portal de propietarios, CRM y API. La entrada de iPhone tiene sus propios márgenes y conserva la navegación dentro de la app. Para conectar Google Calendar, abre el CRM en el navegador.

Swift controla el contenedor y los botones flotantes. Solo comunica los tamaños del área segura y de los controles. La página de iPhone usa esos valores en CSS y el navegador usa su propia presentación.

## Preproducción y producción

Valida los cambios en esta Mac antes de desplegarlos. La Mac mini sirve `sandbox.elmenlabs.com` las 24 horas hasta el traslado a AWS. Después de integrar el PR, actualiza la rama de despliegue en la Mac mini con `git pull --ff-only`. Desde el directorio de Maia, ejecuta el mismo comando Compose que usa esa instalación, con los mismos archivos y el mismo proyecto, y reconstruye los servicios:

```sh
docker compose up -d --build --wait backend worker web
```

Si la instalación usa varios archivos Compose, conserva sus opciones `-f`. El backend aplica las migraciones al arrancar. Desde la raíz del repositorio, ejecuta este comando con el entorno de Python del backend activo antes de distribuir la compilación que abre `/iOS`:

```sh
WEBSITE_URL=https://sandbox.elmenlabs.com python backend/scripts/check_web_routes.py --ios
```

La comprobación verifica la portada web, la entrada `/iOS` y el alias `/iphone` en el dominio público y crea una conversación anónima para verificar la sesión y el proxy. El script de despliegue web comprueba ambas entradas en la vista previa y en el dominio publicado mediante solicitudes de lectura.

## Instalar desde esta Mac

1. Abre `ios/Maia.xcodeproj` en Xcode.
2. En el target **Maia**, abre **Signing & Capabilities**, activa **Automatically manage signing** y selecciona tu equipo de Apple.
3. Conecta y desbloquea el iPhone. Acepta **Confiar** y activa **Modo de desarrollador** si el dispositivo lo solicita.
4. Elige el iPhone como destino del esquema **Maia** y presiona **⌘R**.

Una compilación Debug puede usar un entorno HTTPS de preproducción mediante `MAIA_DEVELOPMENT_ORIGIN` en la configuración de Xcode o en el entorno de lanzamiento. Las compilaciones de distribución usan el dominio público.

## Pruebas de navegación nativa

La política de navegación se puede probar desde la raíz con Swift y sin un iPhone conectado:

```sh
native_test_dir=$(mktemp -d)
xcrun swiftc ios/Maia/NativeNavigation.swift ios/tests/NativeNavigationTests.swift -o "$native_test_dir/navigation-tests"
"$native_test_dir/navigation-tests" frontend/website-routes.json
```

## Pruebas en iPhone

Ejecuta las pruebas del esquema **Maia** con un iPhone desbloqueado. En la configuración Debug, usa `MAIA_BUNDLE_IDENTIFIER=com.elmenlabs.maia.preproduccion` y apunta `MAIA_DEVELOPMENT_ORIGIN` a preproducción para preservar la instalación de uso diario. Los casos usan sesiones de prueba temporales. Verifican que Menú y el acceso al inventario queden visibles sin deslizar al volver del segundo plano, terminar y relanzar la app o recargar tras cerrar el teclado. El caso del cursor escribe al principio y al final de un mensaje de chat. En Debug, las pruebas activan marcas de color temporales en el documento. Además de verificar los marcos, leen píxeles en ambos bordes de las capturas para detectar franjas al reanudar. Xcode adjunta las capturas al resultado.

Requiere iOS 17 o posterior. Si Xcode muestra **PLA Update available**, el titular debe revisar el acuerdo en su cuenta de Apple Developer antes de generar el perfil de firma. [Ayuda de Apple](https://developer.apple.com/help/account/access/resolving-access-issues)

Por AirDrop puedes enviar el enlace al sandbox. En Safari, usa **Compartir → Añadir a pantalla de inicio → Abrir como app web**. [Guía de Apple](https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/ios)
