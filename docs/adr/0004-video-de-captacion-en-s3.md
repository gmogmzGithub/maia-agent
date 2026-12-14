---
status: accepted
---

# Conservar en S3 solo la versión web del video de captación

La captación admite un video opcional, por enlace HTTPS o archivo. Los archivos se almacenan en S3 privado y el worker conserva solo un MP4 optimizado de hasta 25 MB. Conservar el original o varias versiones incrementaría el almacenamiento por inmueble. La conversión asíncrona permite avanzar en el formulario y mantener el video previo mientras se prepara su reemplazo.

Se aceptan MP4, MOV y WebM de hasta 250 MB y dos minutos. La salida usa H.264 y AAC, con resolución máxima equivalente a 720p, orientación y audio del video de origen. Los enlaces anteriores se conservan hasta que alguien guarde un reemplazo. El propietario y el equipo pueden reproducir el archivo en privado. El acceso desde la ficha requiere publicación y exclusividad vigente. Cada autorización de reproducción genera una URL de S3 válida por cinco minutos.

## Configuración

- Configurar `CAPTURE_VIDEO_BUCKET` y `CAPTURE_VIDEO_REGION` en backend y worker. La carga de archivos aparece cuando se configura el bucket.
- En sandbox, `CAPTURE_VIDEO_S3_ENDPOINT` apunta a Garage en la red privada de Docker. El backend lee los rangos de bytes desde Garage y los entrega al reproductor por la misma ruta autorizada. En AWS, dejar esa variable vacía para que la ruta emita el enlace temporal de S3.
- `compose.poc.yaml` carga la configuración privada de video desde `maia-runtime.vars` si existe. La ruta predeterminada vive bajo `$HOME/.local/state/maia-sandbox/video-storage/` y se puede cambiar con `MAIA_SANDBOX_VIDEO_CONFIG`. Garage conserva sus objetos en el volumen `maia-sandbox-video-storage`.
- Usar un bucket con acceso público bloqueado. El rol de ejecución necesita `s3:GetObject`, `s3:PutObject` y `s3:DeleteObject` dentro de `capture-videos/`.
- Configurar la expiración de `capture-videos/original/` como respaldo para cargas interrumpidas. Si el bucket usa versionado, aplicar también expiración a versiones anteriores del prefijo de videos.
- Aplicar la migración `0023_capture_video`. La imagen del backend ya instala FFmpeg y FFprobe.
