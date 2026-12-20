"""Read-only checks against independently recorded facts before reopening a restore."""

import hashlib

from botocore.exceptions import ClientError
from django.test import override_settings


def verify_restoration(record, media, key):
    """Verify the recorded revision, media, and recoverable external effects."""
    check_confirmed_material(record, media, key)
    visit_to_verify(record)
    mail_to_reconcile(record)


def pending_photo_removals(record):
    from procrastinate.contrib.django.models import ProcrastinateJob

    return ProcrastinateJob.objects.filter(
        task_name="remove_capture_file", args={"name": record["photo"]["retired"]}, status="todo"
    )


def media_file(media, name):
    path = (media / name).resolve()
    if not path.is_relative_to(media.resolve()):
        raise ValueError("referencia de archivo fuera del directorio restaurado")
    return path


def check_photo(record, draft, media):
    photo = record["photo"]
    asset = draft.assets.filter(pk=photo["id"]).first()
    material = media_file(media, photo["current"])
    if not asset or asset.file.name != photo["current"] or not material.is_file():
        raise ValueError("foto confirmada ausente")
    if hashlib.sha256(material.read_bytes()).hexdigest() != photo["sha256"]:
        raise ValueError("foto confirmada corrupta")
    if pending_photo_removals(record).count() != 1:
        raise ValueError("retiro pendiente de foto ausente o duplicado")


def check_latest_photo(record, draft, media):
    photo = record["latest_photo"]
    saved = draft.assets.filter(pk=photo["id"], kind="photo").first()
    material = media_file(media, photo["file"])
    if not saved or saved.file.name != photo["file"] or not material.is_file():
        raise ValueError("última foto confirmada ausente")
    if hashlib.sha256(material.read_bytes()).hexdigest() != photo["sha256"]:
        raise ValueError("última foto confirmada corrupta")


def check_video(record):
    from datalayer.capture_video_storage import VideoStorage

    try:
        with VideoStorage().playback(record["video"], None).body as stream:
            material = stream.read()
    except ClientError as error:
        if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 404:
            raise
        raise ValueError("video confirmado ausente") from None
    if hashlib.sha256(material).hexdigest() != record["video_sha256"]:
        raise ValueError("video de otra versión")
    return material


def check_confirmed_material(record, media, key):
    from datalayer.models import CalendarConnection, Capture
    from worker.google_calendar import CalendarError, decrypt

    draft = Capture.objects.filter(pk=record["capture"]).first()
    if draft is None or (draft.revision, draft.owner_id, draft.data.get("title")) != (record["revision"], record["owner"], record["title"]):
        raise ValueError("cambio confirmado o propietario ausente")
    asset = draft.assets.filter(pk=record["asset"]).first()
    material = media_file(media, record["file"])
    if not asset or asset.file.name != record["file"] or not material.is_file():
        raise ValueError(f"archivo ausente: {record['asset']}")
    if hashlib.sha256(material.read_bytes()).hexdigest() != record["sha256"]:
        raise ValueError(f"archivo corrupto: {record['asset']}")
    check_photo(record, draft, media)
    if "latest_photo" in record:
        check_latest_photo(record, draft, media)
    if not draft.videos.filter(pk=record["video"], status="ready").exists():
        raise ValueError("referencia de video ausente")
    check_video(record)
    credential = CalendarConnection.objects.filter(pk=record["credential"]).first()
    if credential is None:
        raise ValueError("credencial de calendario ausente")
    if not key:
        raise ValueError("clave de calendario ausente")
    with override_settings(CALENDAR_ENCRYPTION_KEY=key):
        try:
            decrypt(credential.credentials)
        except CalendarError as error:
            raise ValueError("credencial de calendario ilegible") from error


def visit_to_verify(record):
    from datalayer.models import AppointmentOperation

    operation = AppointmentOperation.objects.filter(pk=record["operation"]).first()
    if (operation is None or operation.sent_at is None or operation.status != "verifying"
            or operation.google_id != record["google_id"]):
        raise ValueError("operación de calendario aceptada ausente")
    return operation


def mail_to_reconcile(record):
    from datalayer.models import CaptureDelivery

    notice = CaptureDelivery.objects.filter(pk=record["notice"], capture_id=record["capture"],
                                            provider="resend", status="uncertain", attempts=1).first()
    if notice is None:
        raise ValueError("intento de correo aceptado ausente")
    return notice
