"""Rehearse restoration with disposable PostgreSQL, capture media, calendar and mail."""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import uuid
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from time import monotonic, sleep
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import urlopen

import django
import httpx
import psycopg
from botocore.exceptions import ClientError
from cryptography.fernet import Fernet
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, execute_from_command_line
from django.db import connection, connections, transaction
from django.test import Client, override_settings
from django.utils import timezone
from PIL import Image
from pypdf import PdfWriter

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def docker(*args, **options):
    return subprocess.run(["docker", *args], check=True, **options)


@contextmanager
def recovery_lease(dsn):
    with psycopg.connect(dsn) as session:
        acquired = session.execute("SELECT pg_try_advisory_lock(735290128)").fetchone()[0]
        if not acquired:
            raise ValueError("segundo procesador")
        yield


def probe_recovery_lease(dsn, *, blocked):
    probe = """
import sys
from scripts.check_restore_preflight import recovery_lease

try:
    with recovery_lease(sys.stdin.read().strip()):
        print("acquired")
except ValueError as exc:
    if str(exc) != "segundo procesador":
        raise
    print("blocked")
"""
    result = subprocess.run(
        [sys.executable, "-c", probe], input=dsn, text=True, capture_output=True,
        cwd=Path(__file__).resolve().parents[1], timeout=10, check=True,
    )
    assert result.stdout.strip() == ("blocked" if blocked else "acquired")
    print("Segundo proceso bloqueado" if blocked else "Bloqueo disponible tras terminar la recuperación")


@contextmanager
def disposable_database(container, database, *, abrupt=False):
    user = "maia_restore"
    docker("run", "--rm", "-d", "--name", container, "-p", "127.0.0.1::5432",
           "-e", f"POSTGRES_USER={user}", "-e", f"POSTGRES_PASSWORD={user}",
           "-e", f"POSTGRES_DB={database}", "postgres:17-alpine", capture_output=True)
    try:
        docker("exec", container, "sh", "-c", 'for i in $(seq 1 30); do '
               'pg_isready -h 127.0.0.1 -U maia_restore && exit 0; '
               'sleep 1; done; exit 1', capture_output=True, timeout=35)
        address = docker("port", container, "5432/tcp", capture_output=True, text=True).stdout.strip()
        yield address.rpartition(":")[2], f"postgresql://{user}:{user}@{address}/{database}"
    finally:
        try:
            if settings.configured:
                connections.close_all()
        finally:
            if abrupt:
                docker("kill", container, capture_output=True)
            else:
                docker("stop", "-t", "2", container, capture_output=True)


def database_sql(container, sql, *, database="postgres"):
    return docker("exec", container, "psql", "-XAt", "-v", "ON_ERROR_STOP=1", "-U", "maia_restore",
                  "-d", database, "-c", sql, text=True, capture_output=True, timeout=15).stdout.strip()


def start_standby(source, target, network, cleanup):
    docker("network", "connect", network, source)
    docker("exec", "--user", "postgres", source, "sh", "-ec",
           "printf '\\nhost replication maia_restore all scram-sha-256\\n' >> \"$PGDATA/pg_hba.conf\"")
    database_sql(source, "SELECT pg_reload_conf()")
    docker("run", "-d", "--name", target, "--network", network, "-p", "127.0.0.1::5432",
           "--user", "postgres", "--entrypoint", "sh",
           "-e", f"PRIMARY_HOST={source}", "-e", "PGPASSWORD=maia_restore", "postgres:17-alpine", "-ec",
           'pg_basebackup -d "host=$PRIMARY_HOST user=maia_restore application_name=restore_standby" '
           '-D "$PGDATA" -R -X stream --checkpoint=fast --no-password; '
           'chmod 700 "$PGDATA"; exec postgres -c listen_addresses="*"',
           capture_output=True)
    cleanup.callback(docker, "rm", "-f", "-v", target, capture_output=True)
    for _ in range(60):
        running = docker("inspect", "--format", "{{.State.Running}}", target, capture_output=True, text=True)
        if running.stdout.strip() != "true":
            docker("logs", "--tail", "25", target)
            raise RuntimeError("La réplica del laboratorio se detuvo")
        if database_sql(source, "SELECT state FROM pg_stat_replication WHERE application_name = 'restore_standby'") == "streaming":
            break
        sleep(.25)
    else:
        docker("logs", "--tail", "25", target)
        raise RuntimeError("La réplica no comenzó a recibir WAL")
    database_sql(source, "ALTER SYSTEM SET synchronous_standby_names = 'restore_standby'")
    database_sql(source, "ALTER SYSTEM SET synchronous_commit = 'remote_apply'")
    database_sql(source, "SELECT pg_reload_conf()")
    for _ in range(40):
        if database_sql(source, "SELECT sync_state FROM pg_stat_replication WHERE application_name = 'restore_standby'") == "sync":
            assert database_sql(source, "SHOW synchronous_commit") == "remote_apply"
            return
        sleep(.25)
    raise RuntimeError("La réplica del laboratorio no quedó síncrona")


@contextmanager
def promoted_database(source, target):
    running = docker("ps", "-q", "--filter", f"name=^/{source}$", capture_output=True, text=True)
    assert not running.stdout.strip(), "El primario debe estar detenido antes de promover la réplica"
    assert database_sql(target, "SELECT pg_is_in_recovery()") == "t"
    assert database_sql(target, "SELECT pg_promote(wait_seconds => 15)") == "t"
    assert database_sql(target, "SELECT pg_is_in_recovery()") == "f"
    database_sql(target, "ALTER DATABASE maia_source RENAME TO maia_restored")
    address = docker("port", target, "5432/tcp", capture_output=True, text=True).stdout.strip()
    yield address.rpartition(":")[2], f"postgresql://maia_restore:maia_restore@{address}/maia_restored"


@contextmanager
def disposable_storage(container, *, volumes=(), abrupt=False):
    bucket = "maia-restore-video"
    config = Path(__file__).resolve().parents[2] / "frontend/e2e/garage.toml"
    mounts = [arg for volume, directory in zip(volumes, ("garage-meta", "garage-objects"))
              for arg in ("-v", f"{volume}:/tmp/{directory}")]
    docker("run", "--rm", "-d", "--name", container, "-p", "127.0.0.1::3900",
           "-v", f"{config}:/etc/garage.toml:ro", *mounts, "-e", f"GARAGE_DEFAULT_BUCKET={bucket}",
           "-e", f"GARAGE_DEFAULT_ACCESS_KEY={os.environ['AWS_ACCESS_KEY_ID']}",
           "-e", f"GARAGE_DEFAULT_SECRET_KEY={os.environ['AWS_SECRET_ACCESS_KEY']}",
           "dxflrs/garage:v2.3.0", "/garage", "server", "--single-node", "--default-bucket",
           capture_output=True)
    try:
        for _ in range(20):
            probe = subprocess.run(["docker", "exec", container, "/garage", "bucket", "info", bucket],
                                   capture_output=True, timeout=3)
            if probe.returncode == 0:
                break
            sleep(1)
        else:
            raise RuntimeError("El almacén desechable no arrancó")
        address = docker("port", container, "3900/tcp", capture_output=True, text=True).stdout.strip()
        with override_settings(CAPTURE_VIDEO_BUCKET=bucket, CAPTURE_VIDEO_REGION="garage",
                               CAPTURE_VIDEO_S3_ENDPOINT=f"http://{address}"):
            yield
    finally:
        if abrupt:
            docker("kill", container, capture_output=True)
        else:
            docker("stop", "-t", "2", container, capture_output=True)


def seed(media, key):
    from datalayer import capture_assets, captures
    from datalayer.models import Advisor, CalendarConnection, User
    from worker.google_calendar import encrypt

    with override_settings(MEDIA_ROOT=media, CALENDAR_ENCRYPTION_KEY=key, ALLOWED_HOSTS=["testserver"]):
        password = "synthetic-restoration-owner-password"
        owner = User.objects.create_user("owner@restore.invalid", phone="+523312349611",
                                         email_verified_at=timezone.now(), password=password)
        stranger = User.objects.create_user("stranger@restore.invalid", phone="+523312349612",
                                            email_verified_at=timezone.now())
        staff = User.objects.create_user("staff@restore.invalid", is_staff=True)
        advisor = Advisor.objects.create(name="Responsable de restauración", user=staff)
        credential = CalendarConnection.objects.create(
            advisor=advisor, email=staff.email, subject="restoration-lab",
            credentials=encrypt({"access_token": "synthetic-restoration"}),
        )
        draft = captures.save_draft(owner, {"title": "Borrador de restauración"}, uuid.uuid4(), 0)
        pdf = BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=300)
        writer.write(pdf)
        capture_assets.upload(
            owner, draft.pk, "plan", uuid.uuid4(), SimpleUploadedFile("plano.pdf", pdf.getvalue()),
        )
        draft.refresh_from_db()
        asset = draft.assets.get()
        browser = Client(enforce_csrf_checks=True)
        session = browser.get("/api/session")
        login = browser.post("/api/capture/account", {
            "action": "login", "email": owner.email, "password": password,
        }, content_type="application/json", HTTP_X_CSRFTOKEN=session.json()["csrf_token"])
        assert login.status_code == 200, login.content
        csrf = browser.get("/api/session").json()["csrf_token"]
        opened = browser.get(f"/api/capture/requests/{draft.pk}")
        assert opened.status_code == 200 and opened.json()["revision"] == draft.revision
        crm = Client()
        crm.force_login(staff)
        return {
            "capture": str(draft.pk), "revision": draft.revision, "owner": owner.pk,
            "title": draft.data["title"],
            "stranger": stranger.pk, "asset": str(asset.pk), "file": asset.file.name,
            "sha256": hashlib.sha256((media / asset.file.name).read_bytes()).hexdigest(),
            "credential": credential.pk,
            "owner_session": {name: browser.cookies[name].value for name in (
                settings.SESSION_COOKIE_NAME, settings.CSRF_COOKIE_NAME,
            )},
            "owner_csrf": csrf,
            "owner_opened_revision": draft.revision,
            "advisor_session": crm.cookies[settings.SESSION_COOKIE_NAME].value,
        }


class LabCalendar:
    def __init__(self, directory):
        self.directory = directory
        self.reads = []

    def busy(self, start, end):
        return []

    def create(self, body):
        from worker.google_calendar import CalendarError

        with (self.directory / body["id"]).open("x") as event:
            json.dump({**body, "etag": "lab-v1", "status": "confirmed"}, event)
        raise CalendarError("google_response_unknown")

    def event(self, event_id):
        self.reads.append(event_id)
        return json.loads((self.directory / event_id).read_text())


def seed_visit(record):
    from datalayer.appointments import submit
    from datalayer.models import CalendarConnection, Conversation, Property, Prospect

    advisor = CalendarConnection.objects.get(pk=record["credential"]).advisor
    prop = Property.objects.create(
        title="Casa de restauración", operation="rent", kind="house", municipality="Zapopan",
        price=12000, published=True, advisor=advisor,
    )
    prospect = Prospect.objects.create(phone="+523312349613", advisor=advisor)
    browser = Client()
    with override_settings(ALLOWED_HOSTS=["testserver"]):
        assert browser.get("/api/session").status_code == 200
    conversation = Conversation.objects.create(
        browser_id=browser.session["browser_id"], prospect=prospect, declared_phone=prospect.phone,
        verified_phone=prospect.phone, phone_verified_at=timezone.now(),
    )
    start = (timezone.localtime() + timedelta(days=3)).replace(hour=10, minute=0, second=0, microsecond=0)
    while start.weekday() >= 5:
        start += timedelta(days=1)
    appointment = submit(conversation, prop, start, request_id=uuid.uuid4())
    operation = appointment.operations.get()
    assert operation.status == "queued" and operation.sent_at is None
    record.update(operation=str(operation.pk), google_id=operation.google_id,
                  prospect_session=browser.cookies[settings.SESSION_COOKIE_NAME].value,
                  conversation=str(conversation.pk), property_title=prop.title)
    return operation


def run_calendar_worker(directory, *, recover):
    django.setup()
    database = settings.DATABASES["default"]
    expected = "maia_restored" if recover else "maia_source"
    if database["NAME"] != expected or database["HOST"] != "127.0.0.1":
        raise RuntimeError("El worker de restauración requiere la base desechable")

    from worker import appointments

    calendar = LabCalendar(directory)
    with patch.object(appointments, "GoogleCalendar", return_value=calendar):
        if recover:
            appointments.maintain()
        execute_from_command_line([
            "manage.py", "procrastinate", "worker", "--queues=appointments",
            "--concurrency=1", "--one-shot", "--delete-jobs=never",
        ])
    (directory.parent / "calendar-reads.json").write_text(json.dumps(calendar.reads))


def calendar_worker(dsn, directory, *, recover=False):
    subprocess.run(
        [sys.executable, "-m", "scripts.check_restore_preflight", "--calendar-worker",
         str(directory), "recover" if recover else "send"],
        check=True, timeout=20, env={**os.environ, "DATABASE_URL": dsn},
    )
    return json.loads((directory.parent / "calendar-reads.json").read_text())


def appointment_jobs(operation):
    from procrastinate.contrib.django.models import ProcrastinateJob

    return ProcrastinateJob.objects.filter(task_name="process_appointment", args={
        "operation_id": str(operation.pk),
    }).order_by("id")


def send_visit(operation, directory, dsn):
    directory.mkdir()
    assert calendar_worker(dsn, directory) == []
    operation.refresh_from_db()
    assert operation.status == "verifying" and operation.sent_at is not None
    assert list(appointment_jobs(operation).values_list("status", flat=True)) == ["succeeded"]
    assert list(directory.iterdir()) == [directory / operation.google_id]


def seed_mail(record):
    from datalayer.deliveries import delivery
    from datalayer.models import Capture

    draft = Capture.objects.select_related("owner").get(pk=record["capture"])
    notice = delivery("email", "restore-owner", draft.owner.email, "Aviso de restauración",
                      "Expediente de laboratorio", capture=draft, attachment={"audience": "owner"})
    record["notice"] = notice.pk
    return notice


def mail_client(receipt_file):
    def accept(request):
        payload = json.loads(request.content)
        event = {
            "id": "restore-mail-event", "provider_id": "restore-mail-receipt",
            "delivery": next(tag["value"] for tag in payload["tags"] if tag["name"] == "capture_delivery"),
            "key": request.headers["Idempotency-Key"], "recipient": payload["to"],
        }
        with receipt_file.open("x") as accepted:
            json.dump(event, accepted)
        raise httpx.ReadTimeout("Respuesta de correo perdida en laboratorio", request=request)

    return httpx.Client(transport=httpx.MockTransport(accept))


def send_mail(notice, receipt_file):
    from worker.capture_delivery import deliver

    with override_settings(CAPTURE_EMAIL_PROVIDER="resend", RESEND_API_KEY="synthetic-restoration",
                           DEFAULT_FROM_EMAIL="equipo@restore.test"), mail_client(receipt_file) as provider:
        deliver(notice.pk, client=provider)
    notice.refresh_from_db()
    assert notice.status == "uncertain" and notice.attempts == 1 and not notice.provider_id
    accepted = json.loads(receipt_file.read_text())
    assert (accepted["delivery"], accepted["recipient"], accepted["key"]) == (
        str(notice.pk), [notice.recipient], f"capture-mail/{notice.pk}/1",
    )


def seed_video(root, record, draft, *, copy=True):
    from datalayer import capture_video
    from datalayer.capture_video_storage import VideoStorage
    from worker.capture_video import maintain

    source = root / "source-video.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=160x90:r=12",
                    "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)], check=True)
    video_id = uuid.uuid4()
    capture_video.upload(draft.owner, draft.pk, draft.revision, video_id,
                         SimpleUploadedFile(source.name, source.read_bytes(), content_type="video/mp4"))
    maintain()
    draft.refresh_from_db()
    projection = capture_video.projection(draft)
    assert projection["state"] == "ready" and projection["attempt_id"] == str(video_id), projection
    with VideoStorage().playback(video_id, None).body as stream:
        material = stream.read()
    if copy:
        (root / "video-backup.mp4").write_bytes(material)
    record.update(revision=draft.revision, video=str(video_id), video_sha256=hashlib.sha256(material).hexdigest())


def seed_photo_rotation(media, record, draft):
    from procrastinate.contrib.django.models import ProcrastinateJob

    from datalayer.capture_assets import rotate, upload

    source = BytesIO()
    Image.new("RGB", (24, 12), "green").save(source, "PNG")
    with override_settings(MEDIA_ROOT=media):
        draft = upload(draft.owner, draft.pk, "photo", uuid.uuid4(),
                       SimpleUploadedFile("foto.png", source.getvalue()))
        photo = draft.assets.get(kind="photo")
        retired = photo.file.name
        draft = rotate(draft.owner, draft.pk, photo.pk, draft.revision)
        photo.refresh_from_db()
        assert ProcrastinateJob.objects.filter(
            task_name="remove_capture_file", args={"name": retired}, status="todo"
        ).exists()
    assert (media / retired).is_file()
    record["photo"] = {
        "id": str(photo.pk), "current": photo.file.name, "retired": retired,
        "sha256": hashlib.sha256((media / photo.file.name).read_bytes()).hexdigest(),
    }
    return draft


def restore_photo_rotation(record, media):
    from datalayer.models import CaptureAsset, User
    from worker.tasks import remove_capture_file

    photo = record["photo"]
    assert CaptureAsset.objects.get(pk=photo["id"]).file.name == photo["current"]
    assert (media / photo["retired"]).is_file()
    with override_settings(MEDIA_ROOT=media, ALLOWED_HOSTS=["testserver"]):
        for _ in range(2):
            remove_capture_file(photo["retired"])
        owner, stranger = Client(), Client()
        owner.force_login(User.objects.get(pk=record["owner"]))
        stranger.force_login(User.objects.get(pk=record["stranger"]))
        url = f"/api/capture/assets/{photo['id']}"
        response = owner.get(url)
        assert response.status_code == 200
        assert hashlib.sha256(b"".join(response.streaming_content)).hexdigest() == photo["sha256"]
        assert stranger.get(url).status_code == 404
    assert not (media / photo["retired"]).exists()
    print("Foto confirmada intacta. Retiro pendiente recuperado y repetido sin efectos adicionales")


def pending_photo_removals(record):
    from procrastinate.contrib.django.models import ProcrastinateJob

    return ProcrastinateJob.objects.filter(
        task_name="remove_capture_file", args={"name": record["photo"]["retired"]}, status="todo"
    )


def check_photo(record, draft, media):
    photo = record["photo"]
    asset = draft.assets.filter(pk=photo["id"]).first()
    material = media / photo["current"]
    if not asset or asset.file.name != photo["current"] or not material.is_file():
        raise ValueError("foto confirmada ausente")
    if hashlib.sha256(material.read_bytes()).hexdigest() != photo["sha256"]:
        raise ValueError("foto confirmada corrupta")
    if pending_photo_removals(record).count() != 1:
        raise ValueError("retiro pendiente de foto ausente o duplicado")


def check_latest_photo(record, draft, media):
    photo = record["latest_photo"]
    saved = draft.assets.filter(pk=photo["id"], kind="photo").first()
    material = media / photo["file"]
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


def preflight(record, media, key):
    from datalayer.models import CalendarConnection, Capture
    from worker.google_calendar import CalendarError, decrypt

    draft = Capture.objects.get(pk=record["capture"])
    if (draft.revision, draft.owner_id, draft.data["title"]) != (record["revision"], record["owner"], record["title"]):
        raise ValueError("cambio confirmado o propietario ausente")
    asset = draft.assets.get(pk=record["asset"])
    material = media / asset.file.name
    if asset.file.name != record["file"] or not material.is_file():
        raise ValueError(f"archivo ausente: {record['asset']}")
    if hashlib.sha256(material.read_bytes()).hexdigest() != record["sha256"]:
        raise ValueError(f"archivo corrupto: {record['asset']}")
    check_photo(record, draft, media)
    if "latest_photo" in record:
        check_latest_photo(record, draft, media)
    if str(draft.videos.get(status="ready").pk) != record["video"]:
        raise ValueError("referencia de video ausente")
    check_video(record)
    credential = CalendarConnection.objects.get(pk=record["credential"])
    if not key:
        raise ValueError("clave de calendario ausente")
    with override_settings(CALENDAR_ENCRYPTION_KEY=key):
        try:
            decrypt(credential.credentials)
        except CalendarError as error:
            raise ValueError("credencial de calendario ilegible") from error


def expect_blocked(reason, check):
    try:
        check()
    except ValueError as error:
        if reason not in str(error):
            raise
        print(f"Bloqueado antes de servir tráfico: {error}")
    else:
        raise AssertionError(f"El control permitió: {reason}")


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


def restore_mail(record, receipt_file):
    from datalayer.capture_mail import store_event
    from datalayer.models import CalendarConnection, CaptureMailEvent
    from worker.capture_delivery import deliver

    notice = mail_to_reconcile(record)
    before = receipt_file.read_bytes()
    receipt = json.loads(before)
    assert receipt["delivery"] == str(notice.pk)
    resends = []

    def observe_resend(request):
        resends.append(request)
        raise httpx.ReadTimeout("Reenvío inesperado en laboratorio", request=request)

    with httpx.Client(transport=httpx.MockTransport(observe_resend)) as provider:
        deliver(notice.pk, client=provider)
        notice.refresh_from_db()
        assert notice.status == "uncertain" and notice.attempts == 1
        for _ in range(2):
            store_event(receipt["id"], receipt["provider_id"], "email.delivered", timezone.now(), receipt["delivery"])
        deliver(notice.pk, client=provider)
    assert not resends and receipt_file.read_bytes() == before
    assert CaptureMailEvent.objects.filter(event_id=receipt["id"]).count() == 1
    with override_settings(ALLOWED_HOSTS=["testserver"]):
        crm = Client()
        crm.force_login(CalendarConnection.objects.get(pk=record["credential"]).advisor.user)
        response = crm.get(f"/api/crm/captures/{record['capture']}")
        assert response.status_code == 200
        row = next(row for row in response.json()["deliveries"] if row["id"] == notice.pk)
        assert (row["status"], row["provider_id"], row["attempts"], row["can_retry"]) == (
            "delivered", receipt["provider_id"], 1, False,
        )
    print("Correo conciliado por el recibo simulado. Una entrega confirmada, cero reenvíos")


def restore_visit(record, directory, dsn):
    from datalayer.models import Notification, ProspectEvent

    operation = visit_to_verify(record)
    assert list(appointment_jobs(operation).values_list("status", flat=True)) == ["succeeded"]
    event_file = directory / record["google_id"]
    before = event_file.read_bytes()
    sleep(max(0, (operation.verify_after - timezone.now()).total_seconds()))
    reads = calendar_worker(dsn, directory, recover=True)
    operation.refresh_from_db()
    appointment = operation.appointment
    assert operation.status == "completed" and appointment.status == "confirmed"
    assert list(appointment_jobs(operation).values_list("status", flat=True)) == ["succeeded", "succeeded"]
    assert appointment.google_id == record["google_id"] and reads == [appointment.google_id]
    assert list(directory.iterdir()) == [event_file] and event_file.read_bytes() == before
    assert Notification.objects.filter(conversation=appointment.conversation, reason="appointment").count() == 1
    assert ProspectEvent.objects.filter(prospect=appointment.prospect, description__startswith="Visita confirmada").count() == 1
    with override_settings(ALLOWED_HOSTS=["testserver"]):
        browser, advisor, stranger = Client(), Client(), Client()
        browser.cookies[settings.SESSION_COOKIE_NAME] = record["prospect_session"]
        advisor.force_login(appointment.advisor.user)
        assert stranger.get("/api/session").status_code == 200
        path = f"/api/conversations/{appointment.conversation_id}"
        assert stranger.get(path).status_code == 404
        conversation, agenda = browser.get(path), advisor.get("/api/crm/appointments")
        assert conversation.status_code == agenda.status_code == 200
        for visit, in (conversation.json()["appointments"], agenda.json()):
            assert (visit["id"], visit["status"], visit["operation_status"]) == (
                str(appointment.pk), "confirmed", "completed",
            )
    print("Cita confirmada en la sesión restaurada y en CRM. Una lectura, cero reenvíos y un aviso interno")


def restore_checks(root, media, dsn, key, *, empty_storage=None):
    from datalayer.capture_video_storage import VideoStorage
    from datalayer.models import User

    record = json.loads((root / "bitacora.json").read_text())
    restored = media / record["file"]
    original = restored.read_bytes()

    def checked():
        preflight(record, media, key)

    restored.unlink()
    expect_blocked("archivo ausente", checked)
    restored.write_bytes(b"PDF corrupto de laboratorio")
    expect_blocked("archivo corrupto", checked)
    restored.write_bytes(original)
    photo = media / record["photo"]["current"]
    original_photo = photo.read_bytes()
    photo.unlink()
    expect_blocked("foto confirmada ausente", checked)
    photo.write_bytes(b"Foto corrupta de laboratorio")
    expect_blocked("foto confirmada corrupta", checked)
    photo.write_bytes(original_photo)
    with transaction.atomic():
        jobs = pending_photo_removals(record)
        assert jobs.count() == 1
        jobs.delete()
        assert not jobs.exists()
        expect_blocked("retiro pendiente de foto ausente", checked)
        transaction.set_rollback(True)
    if empty_storage:
        assert not (root / "video-backup.mp4").exists()
        # Check the failures in a separate store, leaving the recovered object untouched.
        with disposable_storage(empty_storage):
            check_wrong_video(root, record, checked)
    else:
        check_wrong_video(root, record, checked)
        VideoStorage().save_optimized(record["video"], root / "video-backup.mp4")
    video = check_video(record)
    if empty_storage:
        print("MP4 recuperado de Garage con la huella confirmada y sin copia exportada")
    expect_blocked("clave de calendario ausente", lambda: preflight(record, media, ""))
    expect_blocked("credencial de calendario ilegible",
                   lambda: preflight(record, media, Fernet.generate_key().decode()))
    probe_recovery_lease(dsn, blocked=True)
    checked()
    visit_to_verify(record)
    mail_to_reconcile(record)
    with override_settings(MEDIA_ROOT=media, ALLOWED_HOSTS=["testserver"]):
        owner, stranger = Client(enforce_csrf_checks=True), Client()
        for name, value in record["owner_session"].items():
            owner.cookies[name] = value
        stranger.force_login(User.objects.get(pk=record["stranger"]))
        path = f"/api/capture/requests/{record['capture']}"
        draft = owner.get(path)
        assert draft.status_code == 200 and draft.json()["revision"] == record["revision"]
        assert draft.json()["data"]["title"] == record["title"]
        url = next(asset["url"] for asset in draft.json()["assets"] if asset["id"] == record["asset"])
        downloaded = owner.get(url)
        assert downloaded.status_code == 200 and b"".join(downloaded.streaming_content) == original
        assert stranger.get(path).status_code == stranger.get(url).status_code == 404
        video_url = draft.json()["video"]["url"]
        partial = owner.get(video_url, HTTP_RANGE="bytes=0-31")
        assert partial.status_code == 206 and partial["Content-Range"] == f"bytes 0-31/{len(video)}"
        assert partial["Content-Type"] == "video/mp4" and b"".join(partial.streaming_content) == video[:32]
        assert stranger.get(video_url).status_code == 404
        resume_owner_draft(owner, path, draft.json(), record)
    print("Copia íntegra: revisión, PDF y MP4 confirmados, acceso del propietario y rechazo ajeno")
    return record


def check_wrong_video(root, record, checked):
    from datalayer.capture_video_storage import VideoStorage

    expect_blocked("video confirmado ausente", checked)
    VideoStorage().save_optimized(record["video"], root / "source-video.mp4")
    expect_blocked("video de otra versión", checked)


def resume_owner_draft(browser, path, draft, record):
    listing = "/api/capture/requests"
    payload = {
        "id": record["capture"],
        "revision": record["owner_opened_revision"],
        "data": {**draft["data"], "title": "Cambio desde la sesión restaurada"},
    }
    options = {"content_type": "application/json", "HTTP_X_CSRFTOKEN": record["owner_csrf"]}
    stale = browser.post(listing, payload, **options)
    assert stale.status_code == 422 and "La solicitud cambió" in stale.json()["detail"]
    unchanged = browser.get(path).json()
    assert (unchanged["revision"], unchanged["data"]["title"]) == (record["revision"], record["title"])

    payload["revision"] = unchanged["revision"]
    denied = browser.post(listing, payload, content_type="application/json")
    assert denied.status_code == 403
    saved = browser.post(listing, payload, **options)
    assert saved.status_code == 200, saved.content
    persisted = browser.get(path).json()
    assert (persisted["revision"], persisted["data"]["title"]) == (record["revision"] + 1, payload["data"]["title"])
    assert persisted["assets"] == draft["assets"] and persisted["video"] == draft["video"]
    record["resumed_title"] = persisted["data"]["title"]
    print("Sesión propietaria recuperada. HTTP 422 para revisión anterior, 403 sin CSRF y 200 para el nuevo guardado")


def localhost_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def build_browser_frontend(root, backend_port, image):
    recipe = root / "Dockerfile"
    original = (FRONTEND / "Dockerfile").read_text()
    endpoint = "ENV BACKEND_URL=http://backend:8000"
    assert original.count(endpoint) == 1
    recipe.write_text(original.replace(endpoint, f"ENV BACKEND_URL=http://host.docker.internal:{backend_port}"))
    docker("build", "-f", str(recipe), "-t", image, str(FRONTEND), timeout=180)


@contextmanager
def local_server(command, *, cwd, env, log):
    with log.open("wb") as output:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=output, stderr=subprocess.STDOUT)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


@contextmanager
def browser_proxy(image):
    name = f"{image}-proxy"
    docker("run", "--rm", "-d", "--name", name, "-p", "127.0.0.1::3000", image, capture_output=True)
    try:
        address = docker("port", name, "3000/tcp", capture_output=True, text=True).stdout.strip()
        yield f"http://{address}"
    except Exception:
        docker("logs", "--tail", "25", name)
        raise
    finally:
        docker("stop", "-t", "2", name, capture_output=True)


def verify_in_browser(record, root, media, dsn, image, backend_port):
    backend_env = {
        "PATH": os.environ["PATH"], "DJANGO_SETTINGS_MODULE": "maia.settings", "PYTHON_DOTENV_DISABLED": "1",
        "PYTHONUNBUFFERED": "1",
        "DJANGO_SECRET_KEY": settings.SECRET_KEY, "DATABASE_URL": dsn, "CAPTURE_MEDIA_ROOT": str(media),
        "DJANGO_ALLOWED_HOSTS": "localhost,127.0.0.1,host.docker.internal",
        "CAPTURE_VIDEO_BUCKET": settings.CAPTURE_VIDEO_BUCKET,
        "CAPTURE_VIDEO_REGION": settings.CAPTURE_VIDEO_REGION,
        "CAPTURE_VIDEO_S3_ENDPOINT": settings.CAPTURE_VIDEO_S3_ENDPOINT,
        "AWS_ACCESS_KEY_ID": os.environ["AWS_ACCESS_KEY_ID"],
        "AWS_SECRET_ACCESS_KEY": os.environ["AWS_SECRET_ACCESS_KEY"],
        "AWS_EC2_METADATA_DISABLED": "true",
    }
    log = root / "restored-backend.log"
    try:
        with (
            browser_proxy(image) as origin,
            local_server([sys.executable, "manage.py", "runserver", f"127.0.0.1:{backend_port}", "--noreload"],
                         cwd=FRONTEND.parent / "backend", log=log,
                         env={**backend_env, "CSRF_TRUSTED_ORIGINS": origin}) as backend,
        ):
            for _ in range(40):
                if backend.poll() is not None:
                    raise RuntimeError("El backend restaurado se detuvo")
                try:
                    with urlopen(f"{origin}/api/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except (URLError, TimeoutError, ConnectionError):
                    sleep(.25)
            else:
                raise RuntimeError("El proxy restaurado no llegó a estar disponible")
            subprocess.run(["node", "e2e/browser_restore.mjs"], cwd=FRONTEND, check=True, timeout=45,
                           input=json.dumps({**record, "origin": origin, "session_cookie": settings.SESSION_COOKIE_NAME}),
                           text=True)
    except Exception:
        print(log.read_text()[-2500:])
        raise


def confirm_before_loss(record):
    with override_settings(ALLOWED_HOSTS=["testserver"]):
        browser = Client(enforce_csrf_checks=True)
        for name, value in record["owner_session"].items():
            browser.cookies[name] = value
        draft = browser.get(f"/api/capture/requests/{record['capture']}")
        assert draft.status_code == 200 and draft.json()["revision"] == record["revision"]
        title = "Último cambio confirmado"
        confirmed = browser.post("/api/capture/requests", {
            "id": record["capture"], "revision": record["revision"],
            "data": {**draft.json()["data"], "title": title},
        }, content_type="application/json", HTTP_X_CSRFTOKEN=record["owner_csrf"])
        assert confirmed.status_code == 200, confirmed.content
        assert confirmed.json()["data"]["title"] == title
        assert confirmed.json()["revision"] == record["revision"] + 1
        record.update(title=title, revision=confirmed.json()["revision"])
    print("Título confirmado por HTTP 200 antes de la pérdida del primario")


def confirm_photo_before_loss(record, source, network, image, volume):
    from datalayer.models import CaptureAsset

    name = f"{source}-upload"
    docker("run", "-d", "--rm", "--name", name, "--network", network, "-p", "127.0.0.1::8000",
           "-v", f"{volume}:/media", "-e", "CAPTURE_MEDIA_ROOT=/media",
           "-e", f"DATABASE_URL=postgresql://maia_restore:maia_restore@{source}:5432/maia_source",
           "-e", "PYTHON_DOTENV_DISABLED=1", "-e", f"DJANGO_SECRET_KEY={settings.SECRET_KEY}",
           image, "python", "manage.py", "runserver", "0.0.0.0:8000", "--noreload", capture_output=True)
    try:
        address = docker("port", name, "8000/tcp", capture_output=True, text=True).stdout.strip()
        with httpx.Client(base_url=f"http://{address}", cookies=record["owner_session"],
                          timeout=4, trust_env=False) as browser:
            for _ in range(40):
                try:
                    if browser.get("/api/health").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                sleep(.25)
            else:
                raise RuntimeError("El servidor desechable de carga no arrancó")
            png = BytesIO()
            Image.new("RGB", (32, 16), "purple").save(png, "PNG")
            upload_id = uuid.uuid4()
            response = browser.post(f"/api/capture/requests/{record['capture']}/upload",
                                    data={"kind": "photo", "request_id": str(upload_id)},
                                    files={"file": ("recien-confirmada.png", png.getvalue(), "image/png")},
                                    headers={"X-CSRFToken": record["owner_csrf"]})
            assert response.status_code == 200, response.text
            result = response.json()
            assert result["revision"] == record["revision"] + 1
            asset = CaptureAsset.objects.get(capture_id=record["capture"], request_id=upload_id)
            url = next(item["url"] for item in result["assets"] if item["id"] == str(asset.pk))
            confirmed = browser.get(url)
            assert confirmed.status_code == 200 and confirmed.content
            record.update(revision=result["revision"], latest_photo={
                "id": str(asset.pk), "file": asset.file.name, "url": url,
                "sha256": hashlib.sha256(confirmed.content).hexdigest(),
            })
    except Exception:
        docker("logs", "--tail", "20", name)
        raise
    finally:
        docker("kill", name, capture_output=True)
    print("Última foto confirmada por HTTP 200. Servidor de carga eliminado, volumen conservado")


def recover_latest_photo(record, media, volume):
    from datalayer.models import Capture

    draft = Capture.objects.get(pk=record["capture"])
    expect_blocked("última foto confirmada ausente", lambda: check_latest_photo(record, draft, media))
    name = Path(record["latest_photo"]["file"])
    assert name.parent == Path("capture")
    docker("run", "--rm", "--network", "none", "-v", f"{volume}:/survives:ro", "-v", f"{media}:/restored",
           "postgres:17-alpine", "cp", f"/survives/{name}", f"/restored/{name}")
    check_latest_photo(record, draft, media)
    print("Foto posterior al respaldo recuperada del volumen con la huella confirmada")


def main(*, browser=False, synchronous=False):
    identity = f"maia-restore-f5-{uuid.uuid4().hex[:12]}"
    source, target = f"{identity}-source", f"{identity}-target"
    user = "maia_restore"
    os.environ.update(AWS_ACCESS_KEY_ID="GK" + "a1b2" * 6, AWS_SECRET_ACCESS_KEY="a1b2" * 16,
                      AWS_EC2_METADATA_DISABLED="true")
    with tempfile.TemporaryDirectory(prefix="maia-restore-f5-") as directory, ExitStack() as cleanup:
        root = Path(directory)
        video_volumes = ()
        if browser:
            backend_port = localhost_port()
            image = f"{identity}-web"
            build_browser_frontend(root, backend_port, image)
            cleanup.callback(docker, "image", "rm", image, capture_output=True)
        if synchronous:
            network = f"{identity}-replication"
            docker("network", "create", network, capture_output=True)
            cleanup.callback(docker, "network", "rm", network, capture_output=True)
            upload_image = f"{identity}-backend"
            docker("build", "-t", upload_image, str(FRONTEND.parent / "backend"), timeout=180)
            cleanup.callback(docker, "image", "rm", upload_image, capture_output=True)
            media_volume = f"{identity}-fresh-media"
            docker("volume", "create", media_volume, capture_output=True)
            cleanup.callback(docker, "volume", "rm", media_volume, capture_output=True)
            video_volumes = (f"{identity}-video-meta", f"{identity}-video-blocks")
            for volume in video_volumes:
                docker("volume", "create", volume, capture_output=True)
                cleanup.callback(docker, "volume", "rm", volume, capture_output=True)
        with disposable_database(source, "maia_source", abrupt=synchronous) as (_, dsn):
            os.environ.update(PYTHON_DOTENV_DISABLED="1", DJANGO_SETTINGS_MODULE="maia.settings",
                              DJANGO_SECRET_KEY="synthetic-restoration-secret",
                              DATABASE_URL=dsn)
            django.setup()
            assert settings.DATABASES["default"]["NAME"] == "maia_source"
            call_command("migrate", verbosity=0, interactive=False)
            key = Fernet.generate_key().decode()
            record = seed(root / "source-media", key)
            with override_settings(CALENDAR_ENCRYPTION_KEY=key):
                operation = seed_visit(record)
            notice = seed_mail(record)
            with (root / "stale.dump").open("wb") as backup:
                docker("exec", source, "pg_dump", "-U", user, "-Fc", "maia_source", stdout=backup)
            if synchronous:
                start_standby(source, target, network, cleanup)

            from datalayer.models import Capture

            draft = Capture.objects.select_related("owner").get(pk=record["capture"])
            updated = seed_photo_rotation(root / "source-media", record, draft)
            record["revision"] = updated.revision
            if not synchronous:
                with disposable_storage(f"{source}-objects"):
                    seed_video(root, record, updated)
            with override_settings(CALENDAR_ENCRYPTION_KEY=key):
                send_visit(operation, root / "calendar-provider", dsn)
            send_mail(notice, root / "mail-provider.json")
            shutil.copytree(root / "source-media", root / "media-backup")
            if synchronous:
                with connection.cursor() as cursor:
                    cursor.execute("SHOW synchronous_commit")
                    assert cursor.fetchone()[0] == "remote_apply"
            confirm_before_loss(record)
            if synchronous:
                confirm_photo_before_loss(record, source, network, upload_image, media_volume)
                with disposable_storage(f"{source}-objects", volumes=video_volumes, abrupt=True):
                    seed_video(root, record, Capture.objects.get(pk=record["capture"]), copy=False)
                print("Video listo antes del corte. Contenedor de Garage eliminado y volúmenes conservados")
            (root / "bitacora.json").write_text(json.dumps(record))
            if not synchronous:
                with (root / "source.dump").open("wb") as backup:
                    docker("exec", source, "pg_dump", "-U", user, "-Fc", "maia_source", stdout=backup)
        print("Servidor de origen retirado. Restauración en un contenedor nuevo")
        started = monotonic()

        restored_database = promoted_database(source, target) if synchronous else disposable_database(target, "maia_restored")
        with restored_database as (port, dsn):
            docker("exec", target, "createdb", "-U", user, "maia_stale")
            with (root / "stale.dump").open("rb") as backup:
                docker("exec", "-i", target, "pg_restore", "--exit-on-error",
                       "-U", user, "-d", "maia_stale", stdin=backup)
            connection.settings_dict.update(PORT=port, NAME="maia_stale")
            expect_blocked("cambio confirmado", lambda: preflight(record, root / "media-backup", key))
            expect_blocked("operación de calendario aceptada ausente", lambda: visit_to_verify(record))
            expect_blocked("intento de correo aceptado ausente", lambda: mail_to_reconcile(record))
            connection.close()
            if not synchronous:
                with (root / "source.dump").open("rb") as backup:
                    docker("exec", "-i", target, "pg_restore", "--exit-on-error",
                           "-U", user, "-d", "maia_restored", stdin=backup)
            connection.settings_dict["NAME"] = "maia_restored"
            media = root / "restored-media"
            backup = root / "media-backup"
            shutil.copytree(backup, media)
            if synchronous:
                recover_latest_photo(record, media, media_volume)
            with disposable_storage(f"{target}-objects", volumes=video_volumes), recovery_lease(dsn):
                record = restore_checks(root, media, dsn, key,
                                        empty_storage=f"{target}-empty" if synchronous else None)
                restore_photo_rotation(record, media)
                restore_mail(record, root / "mail-provider.json")
                restore_visit(record, root / "calendar-provider", dsn)
                check_video(record)
                if browser:
                    verify_in_browser(record, root, media, dsn, image, backend_port)
            assert (backup / record["photo"]["retired"]).is_file()
            probe_recovery_lease(dsn, blocked=False)
            print(f"Restauración y controles del laboratorio: {monotonic() - started:.2f} s")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--calendar-worker"]:
        run_calendar_worker(Path(sys.argv[2]), recover=sys.argv[3] == "recover")
    else:
        main(browser="--browser" in sys.argv[1:], synchronous="--synchronous" in sys.argv[1:])
