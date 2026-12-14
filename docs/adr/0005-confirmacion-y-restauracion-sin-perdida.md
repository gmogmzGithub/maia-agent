---
status: accepted
---

# Conservar cambios confirmados al recuperar el servicio

Guillermo aprobó en Q12 del diseño general de TDD que la pérdida total del
servidor no permita perder cambios que Maia ya confirmó, y que la restauración
de base, archivos y referencias se demuestre en hasta una hora para el perfil
inicial acordado. Restaurar una copia antigua consistente no satisface el
criterio si faltan cambios confirmados posteriores. Esta exigencia prioriza
integridad frente a aceptar la ventana de pérdida de un respaldo periódico.

La decisión fija una condición de aceptación para RC, no una capacidad ya
implementada ni una contratación de infraestructura. La arquitectura de
persistencia y copias externas debe demostrarla antes de aceptar RC, conservando
el estado de las acciones externas para impedir duplicados. Los ensayos se
harán aislados, con proveedores y envío desactivados durante la comprobación.
Referencia: [Q12 y diseño general](../design/tdd-general.md).
