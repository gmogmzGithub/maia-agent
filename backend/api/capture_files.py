"""Authorized delivery of the files attached to a capture."""
from botocore.exceptions import ClientError
from django.http import FileResponse, Http404, HttpResponse, HttpResponseRedirect

from datalayer.access import can_read_capture
from datalayer.capture_approval import active_agreement
from datalayer.capture_video_storage import VideoStorage
from datalayer.models import CaptureAsset, CaptureVideo


def _require_read(user, capture, *, requires_published_capture=False):
    if user.is_authenticated and (
        can_read_capture(user, capture) or (user.pk == capture.owner_id and user.email_verified_at)
    ):
        return
    if (
        (not requires_published_capture or capture.status == "published")
        and capture.property_id
        and capture.property.published
        and active_agreement(capture)
    ):
        return
    raise Http404


def _file_response(file, content_type, **options):
    response = FileResponse(file, content_type=content_type, **options)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def play_video(user, video_id, byte_range):
    row = CaptureVideo.objects.select_related("capture__property").get(pk=video_id, status="ready")
    _require_read(user, row.capture, requires_published_capture=True)
    try:
        playback = VideoStorage().playback(row.pk, byte_range)
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") == "InvalidRange":
            return HttpResponse(status=416)
        raise
    if isinstance(playback, str):
        return HttpResponseRedirect(playback)
    response = _file_response(
        playback.body, "video/mp4", status=206 if playback.content_range else 200
    )
    response["Accept-Ranges"] = "bytes"
    response["Content-Length"] = playback.size
    if playback.content_range:
        response["Content-Range"] = playback.content_range
    return response


def read_asset(user, asset_id):
    row = CaptureAsset.objects.select_related("capture__property").get(pk=asset_id)
    _require_read(user, row.capture)
    pdf = row.content_type == "application/pdf"
    response = _file_response(
        row.file.open("rb"),
        row.content_type,
        as_attachment=pdf,
        filename="plano.pdf" if pdf else "imagen.webp",
    )
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response
