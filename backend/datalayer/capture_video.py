"""Ownership, transitions and cleanup for the video of a capture."""

import logging
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from datalayer.capture_errors import CaptureError
from datalayer.capture_video_storage import VideoStorage
from datalayer.models import Capture, CaptureVideo

logger = logging.getLogger(__name__)

MAX_INPUT = 250_000_000
MAX_OUTPUT = 25_000_000
MAX_DURATION = 120
IN_PROGRESS = ("uploading", "pending")
EXTENSIONS = {".mp4", ".mov", ".webm"}


def video_url(video_id):
    return f"/api/capture/videos/{video_id}"


def projection(capture):
    rows = (capture.read_videos if hasattr(capture, "read_videos")
            else list(capture.videos.exclude(status="removed").order_by("-created_at")[:2]))
    ready = next((row for row in rows if row.status == "ready"), None)
    latest = next(iter(rows), None)
    return {
        "attempt_id": str(latest.pk) if latest else None,
        "url": video_url(ready.pk) if ready else None,
        "state": latest.status if latest else None,
        "error": latest.error if latest and latest.status == "failed" else "",
    }


def _retire(capture, *, pending_only=False):
    statuses = (*IN_PROGRESS, "failed") if pending_only else (*IN_PROGRESS, "failed", "ready")
    capture.videos.filter(status__in=statuses).update(
        status="removed", cleanup_pending=True, updated_at=timezone.now()
    )


def apply_link_change(capture, links):
    previous = capture.data.get("videos", [])
    if links == previous:
        return
    if len(links) > 1:
        raise CaptureError(
            "La solicitud admite un solo video.", code="video_limit_exceeded", field="videos"
        )
    _retire(capture)


def check_submission(capture):
    if capture.videos.filter(status__in=IN_PROGRESS).exists():
        raise CaptureError(
            "Espera a que el video esté listo o cancela la carga antes de enviar.",
            code="video_processing",
            field="videos",
        )


def set_link(owner, capture_id, revision, links):
    from datalayer.capture_schemas import CaptureData
    from datalayer.captures import check_revision

    with transaction.atomic():
        capture = Capture.objects.select_for_update().get(
            pk=capture_id, owner=owner, status="draft"
        )
        check_revision(capture, revision)
        if not isinstance(links, list) or len(links) > 1:
            raise ValueError("La solicitud admite un solo video.")
        values = CaptureData.model_validate({**capture.data, "videos": links})
        _retire(capture)
        capture.data = {**capture.data, "videos": values.videos}
        capture.revision += 1
        capture.save(update_fields=["data", "revision", "updated_at"])
    return capture


@transaction.atomic
def cancel(owner, capture_id, attempt_id):
    capture = Capture.objects.select_for_update().get(pk=capture_id, owner=owner, status="draft")
    capture.videos.filter(pk=attempt_id, status__in=(*IN_PROGRESS, "failed")).update(
        status="removed", cleanup_pending=True, updated_at=timezone.now(),
    )
    return capture


def upload(owner, capture_id, revision, request_id, uploaded_file):
    from datalayer.captures import check_revision

    if Path(uploaded_file.name).suffix.lower() not in EXTENSIONS:
        raise ValueError("Selecciona un video MP4, MOV o WebM.")
    if not 0 < uploaded_file.size <= MAX_INPUT:
        raise ValueError("El video debe pesar como máximo 250 MB.")
    if not settings.CAPTURE_VIDEO_BUCKET:
        raise ValueError("La carga de videos aún no está disponible. Puedes agregar un enlace.")
    with transaction.atomic():
        capture = Capture.objects.select_for_update().get(
            pk=capture_id, owner=owner, status="draft"
        )
        if capture.videos.filter(pk=request_id).exists():
            return capture
        check_revision(capture, revision)
        if capture.videos.filter(status__in=IN_PROGRESS).exists():
            raise ValueError("Espera a que termine la carga actual o cancélala.")
        _retire(capture, pending_only=True)
        row = capture.videos.create(pk=request_id, status="uploading")
    try:
        VideoStorage().save_original(row.pk, uploaded_file.file, uploaded_file.size)
    except Exception:
        _fail(row, "No pudimos guardar el video. Intenta subirlo de nuevo.")
        _clean_after_late_write(row)
        raise
    if not CaptureVideo.objects.filter(pk=row.pk, status="uploading").update(
        status="pending", updated_at=timezone.now()
    ):
        _clean_after_late_write(row)
    capture.refresh_from_db()
    return capture


def _fail(row, message):
    CaptureVideo.objects.filter(pk=row.pk, status__in=IN_PROGRESS).update(
        status="failed", error=message, cleanup_pending=True, updated_at=timezone.now()
    )


@transaction.atomic
def _accept(row):
    capture = Capture.objects.select_for_update().get(pk=row.capture_id)
    if capture.status != "draft" or not capture.videos.filter(pk=row.pk, status="pending").exists():
        _clean_after_late_write(row)
        return
    capture.videos.filter(status="ready").update(
        status="removed", cleanup_pending=True, updated_at=timezone.now()
    )
    capture.videos.filter(pk=row.pk).update(
        status="ready", cleanup_pending=True, updated_at=timezone.now()
    )
    capture.data = {**capture.data, "videos": []}
    capture.revision += 1
    capture.save(update_fields=["data", "revision", "updated_at"])


def public_url(capture):
    ready = capture.videos.filter(status="ready").first()
    return video_url(ready.pk) if ready else None


def _clean_after_late_write(row):
    CaptureVideo.objects.filter(pk=row.pk, status__in=("removed", "failed")).update(
        cleanup_pending=True, updated_at=timezone.now()
    )


def maintain(transcode):
    """Advance one pending attempt and clean retired objects under the worker's lock."""
    if not settings.CAPTURE_VIDEO_BUCKET:
        return
    now = timezone.now()
    (
        CaptureVideo.objects.filter(status="uploading", updated_at__lt=now - timedelta(hours=1))
        | CaptureVideo.objects.filter(
            status="pending",
            updated_at__lt=now - timedelta(hours=1),
            created_at__lt=now - timedelta(days=1),
        )
    ).update(
        status="failed",
        error="La carga venció. Selecciona el video de nuevo.",
        cleanup_pending=True,
        updated_at=now,
    )
    row = CaptureVideo.objects.filter(status="pending").order_by("updated_at").first()
    if row is None and not CaptureVideo.objects.filter(cleanup_pending=True).exists():
        return
    objects = VideoStorage()
    if row:
        _process(row, objects, transcode, now)
    _clean(objects)


def _process(row, objects, transcode, now):
    try:
        with TemporaryDirectory() as folder:
            source, target = Path(folder) / "original", Path(folder) / "video.mp4"
            objects.download_original(row.pk, source)
            if not 0 < source.stat().st_size <= MAX_INPUT:
                raise ValueError("No pudimos leer el video. Prueba con otro MP4, MOV o WebM.")
            transcode(source, target)
            objects.save_optimized(row.pk, target)
        _accept(row)
    except ValueError as exc:
        _fail(row, str(exc))
        _clean_after_late_write(row)
    except Exception:
        logger.exception("Capture video processing failed: %s", row.pk)
        if row.created_at < now - timedelta(days=1):
            _fail(row, "No pudimos procesar el video. Intenta subirlo de nuevo.")
        else:
            CaptureVideo.objects.filter(pk=row.pk, status="pending").update(updated_at=now)
        _clean_after_late_write(row)


def _clean(objects):
    for retired in CaptureVideo.objects.filter(cleanup_pending=True).order_by("updated_at")[:25]:
        try:
            if not objects.clean(retired.pk, keep_optimized=retired.status == "ready"):
                logger.warning("Capture video cleanup incomplete: %s", retired.pk)
                continue
            CaptureVideo.objects.filter(
                pk=retired.pk,
                status=retired.status,
                updated_at=retired.updated_at,
            ).update(cleanup_pending=False)
        except Exception:
            logger.exception("Capture video cleanup failed: %s", retired.pk)
