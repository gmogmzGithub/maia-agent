# Avisos al propietario

13 de diciembre de 2026. [Diseño y configuración real](../design/avisos-propietario-exclusividad.md).

- Batería completa: 410 backend aprobadas, 2 omitidas; 91 frontend aprobadas. Tipos, Ruff, compilación de imágenes y proxy real correctos. Sin nuevas migraciones para estos avisos.
- Cobertura: canales predeterminados, deduplicación, omisión de invitaciones al aceptar o renovar, publicación desde ambos accesos, republicación bajo el mismo acuerdo, fallos independientes, número cambiado/no verificado/simulado, resultados HTTP, callback anticipado y estados sin retroceso. La simulación no hace solicitudes de red y las plantillas del propietario se excluyen del seguimiento comercial.
- Interfaz: varias aceptaciones con acciones individuales, desaparición del pendiente después de aceptar y distinción entre correo entregado y WhatsApp simulado.
- Despliegue local conservando los manifiestos existentes de correo, Google y POC. Se detuvo el worker anterior antes de actualizar para que no procesara un canal nuevo con el transporte anterior.

## Comprobación en la sesión real de prueba

En Chrome privado, sobre `sandbox.elmenlabs.com/propietarios`, la cuenta de Renato mostró «Tu propiedad fue aprobada» antes del celular compacto. La tarjeta «Casa con patio» mostró «Acción pendiente · Aceptar exclusividad», acceso para revisar el acuerdo, correo entregado y WhatsApp simulado sin envío. «Revisar acuerdo» abrió y enfocó el contrato, con consentimiento sin marcar y «Aceptar exclusividad» deshabilitado.

Se preparó únicamente el aviso simulado que faltaba para la aprobación existente. No se reenvió su correo, aceptó el acuerdo ni publicó el inmueble. El propietario conserva esa decisión. La intervención del usuario en Chrome terminó la comprobación de lectura.

## Pendiente externo

Registrar/configurar las plantillas preparadas y comprobar su aprobación en Meta, sincronizar y verificar entrega real sobre un celular con prueba de posesión real. No se crearon plantillas ni se enviaron WhatsApps reales en esta ejecución. Los estados simulados no acreditan recepción ni se convierten en mensajes reales al desactivar el modo de prueba.
