# Maia para iPhone

Maia abre [el sandbox](https://sandbox.elmenlabs.com/) en una vista web de iOS. Usa las pantallas y los datos del sitio, incluidos el chat, el inventario, propietarios y el CRM. La app requiere internet y tiene su propia sesión. Para conectar una cuenta de Google Calendar, abre el CRM en el navegador e inicia sesión allí.

## Instalar desde esta Mac

1. Abre `ios/Maia.xcodeproj` en Xcode.
2. En el target **Maia**, abre **Signing & Capabilities**, activa **Automatically manage signing** y selecciona tu equipo de Apple.
3. Conecta y desbloquea el iPhone. Acepta **Confiar** y activa **Modo de desarrollador** si el dispositivo lo solicita.
4. Elige el iPhone como destino del esquema **Maia** y presiona **⌘R**.

Requiere iOS 17 o posterior. Si Xcode muestra **PLA Update available**, el titular debe revisar el acuerdo en su cuenta de Apple Developer antes de generar el perfil de firma. [Ayuda de Apple](https://developer.apple.com/help/account/access/resolving-access-issues)

Por AirDrop puedes enviar el enlace al sandbox. En Safari, usa **Compartir → Añadir a pantalla de inicio → Abrir como app web**. [Guía de Apple](https://support.apple.com/guide/iphone/open-as-web-app-iphea86e5236/ios)
