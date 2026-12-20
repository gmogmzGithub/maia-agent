# Seguimiento de una cartera durante 28 días

19 de diciembre de 2026. Las dos carteras completaron el ciclo en PostgreSQL desechable. Antes de ingresar el primer mensaje, el simulador registró una identidad, un canal y un guion para cada prospecto. Al terminar el día 28, avanzó hasta el día 29 para comprobar el cierre. Contrastó ambas bitácoras con las conversaciones y los intentos que devolvió el CRM.

| Resultado | 12 prospectos | 100 prospectos |
|---|---:|---:|
| Entradas por website | 8 | 59 |
| Entradas por WhatsApp simulado | 4 | 41 |
| Prospectos conciliados individualmente | 12 | 100 |
| Seguimientos esperados y entregados al destinatario correcto | 53 | 441 |
| Seguimientos extra o duplicados | 0 | 0 |
| Visitas confirmadas | 4 | 32 |
| Visitas abandonadas antes de confirmar y recuperadas como pendiente | 1 | 8 |
| Traspasos contestados por el asesor a las cuatro horas | 1 | 8 |
| Respuestas demoradas a propósito, detectadas y atendidas | 1 | 8 |

**Los nueve retrasos fueron controles deliberados.** El prospecto pidió atención humana y el asesor simulado dejó pasar el plazo. El CRM mostró el pendiente vencido, el asesor respondió y el prospecto vio la respuesta en su sesión.

## Qué se comprobó

- El silencio permitió los envíos previstos en los días 1, 5, 7, 14, 18, 22, 26 y 28. Una respuesta justo antes del envío suprimió ese intento. Volver el día 12 conservó el ciclo y actualizó la zona de búsqueda en la plantilla posterior.
- La falta de permiso produjo cero seguimientos. La baja cerró el ciclo y la consulta posterior conservó la baja. Repetir el webhook, la programación y el trabajo de entrega conservó un envío por prospecto y día. El proveedor de prueba registró el destinatario y devolvió el acuse de entrega por el webhook.
- El prospecto confirmó por botón web o por botón simulado de WhatsApp. La cartera incluyó reprogramación, cancelación, asistencia e inasistencia. El asesor encontró la tarea al finalizar la visita y registró el resultado. Tras la cancelación, la reactivación explícita retomó únicamente los días restantes.
- Tras un día hábil, la visita sin confirmar apareció en los pendientes con inmueble, horarios consultados, responsable y permiso. Revisarla exigió registrar el resultado. Confirmar la cita retiró el pendiente. El cálculo usa la hora de Guadalajara y salta sábados y domingos. Cuando dos prospectos confirmaron el mismo horario, uno conservó la cita y el otro pudo confirmar el siguiente horario.
- El asesor contestó desde el CRM. Una segunda transmisión con la misma clave conservó una sola respuesta. En WhatsApp, la solicitud quedó abierta hasta el acuse de entrega. Marcar al prospecto «En atención» conservó el pendiente y permitió notificar de nuevo si el prospecto volvió a pedir atención.
- En una prueba adicional, 100 sesiones enviaron su consulta a la vez a la web, al backend y al worker del laboratorio. Las 100 recibieron una respuesta y dejaron un traspaso localizable en el CRM. El corte de proceso con un segundo mensaje en cola recuperó la conversación en 53 segundos y conservó una respuesta.

## Canales y proveedores

| Recorrido | Evidencia |
|---|---|
| Website y celulares | Chromium de escritorio, Pixel 7 y WebKit con perfil de iPhone 13 abrieron una ficha, consultaron horarios y conciliaron la respuesta visible con el CRM. |
| Enlace de Instagram | Un enlace en una página de origen simulada abrió la ficha con referencia de Instagram en WebKit móvil. La consulta continuó en el website. Los DM de Instagram siguen fuera de cobertura. |
| WhatsApp | Entradas y acuses por el webhook de Maia, plantillas y transporte simulados. La cohorte usó identidades sintéticas. |
| Modelo real | Tres turnos sobre una renta de hasta 20 000 MXN. Maia conservó el presupuesto al pasar de Zapopan a Guadalajara y registró el traspaso solicitado sin exigir teléfono. |
| Google Calendar conectado | La confirmación repetida creó una cita de prueba sin invitados. El CRM la movió de las 10:00 a las 11:00 del 21 de diciembre. El identificador de Google se conservó. Al cancelarla, sesión del prospecto, CRM y Google coincidieron. |
| Telegram real | El bot envió al chat privado de Guillermo la verificación inicial, el aviso de traspaso de la conversación con el modelo real y el resultado de la corrida. Telegram devolvió los recibos 46, 47 y 48. |

Los días, las personas y los dispositivos móviles se emularon. En la cartera, el simulador despachó el trabajo con reloj controlado contra las funciones del worker y el modelo determinista. La ráfaga de consultas, el reinicio del worker, la conversación con modelo real y la visita contra Google fueron corridas separadas. Los celulares del escenario web representaron números previamente verificados. La interfaz del laboratorio conserva su modo de verificación simulada.

El laboratorio móvil quedó actualizado con las migraciones 0025 y 0026, 84 propiedades publicadas y cuatro captaciones. Los cuatro recorridos de entrada dejaron en la base tanto los horarios consultados como el plazo de revisión.

**Regresión final.** Pasaron 1 283 pruebas del backend, con dos omisiones, y 108 del frontend. Chromium y WebKit verificaron la respuesta del asesor y la revisión de la visita desde la interfaz. Pasaron TypeScript, la compilación del frontend, Ruff, la comprobación de migraciones y la creación y lectura de una conversación desde el proxy del laboratorio.

## Repetir

Los siguientes comandos se ejecutan desde la raíz con Docker y las dependencias del proyecto instaladas.

```sh
bash scripts/test-lead-portfolio.sh
bash scripts/test-capture-browser.sh --browser chromium lead-portfolio.spec.ts
bash scripts/test-worker-interruption.sh conversation-queued
```

El primer comando crea su propio servidor PostgreSQL, imprime el directorio de evidencia y genera un JSONL por cartera. Cada línea vincula el número de prospecto planificado con sus turnos, conversación, cita o comparación de entregas. Para conservar el informe en un directorio elegido, define `MAIA_PORTFOLIO_EVIDENCE`.

Para probar los dispositivos y el enlace contra el laboratorio móvil ya levantado, ejecuta `node frontend/e2e/lead-entry.mjs <directorio-del-laboratorio> <bitácora.jsonl>`. La prueba de Calendar usa `backend/scripts/check_connected_visit.py` con `MAIA_CALENDAR_BRIDGE` como lista JSON de argumentos del proceso que ejecuta `backend/scripts/lead_calendar_bridge.py --advisor <nombre>` en el servicio conectado. El adaptador comprueba que las modificaciones corresponden al evento de prueba y usa la conexión del asesor en ese servicio.
