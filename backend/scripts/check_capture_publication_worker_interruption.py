"""Rehearse worker loss around the commit of an authorized publication."""

import os
import signal
import sys
import tempfile
import uuid
from collections import Counter
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from threading import Event
from time import monotonic
from unittest.mock import patch

import django
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management import call_command, execute_from_command_line
from django.test import Client
from django.utils import timezone
from PIL import Image

from scripts.check_capture_file_worker_interruption import wait_for, worker
from scripts.check_restore_preflight import disposable_database

DATABASE = "maia_publication_worker"
MODULE = "scripts.check_capture_publication_worker_interruption"


def require_lab():
    database = settings.DATABASES["default"]
    assert database["NAME"] == DATABASE and database["HOST"] == "127.0.0.1"
    assert not settings.TELEGRAM_BOT_TOKEN and not settings.WHATSAPP_ACCESS_TOKEN


def run_worker(phase, capture_id, marker):
    django.setup()
    require_lab()
    from datalayer import publication_authorization as publication
    from datalayer.models import Capture

    if phase != "normal":
        property_id = Capture.objects.values_list("property_id", flat=True).get(pk=capture_id)
        name = "set_publication" if phase == "before" else "publish"
        target = property_id if phase == "before" else capture_id
        operation = getattr(publication, name)

        def suspend(pk, *args, **kwargs):
            result = operation(pk, *args, **kwargs)
            if pk == target:
                Path(marker).touch()
                Event().wait()
            return result

        with patch.object(publication, name, suspend):
            start_worker()
    else:
        start_worker()


def start_worker():
    execute_from_command_line([
        "manage.py", "procrastinate", "worker", "--queues=notifications", "--concurrency=1",
    ])


def queue_publication(phase, owner, advisor, photo, size):
    from datalayer.capture_catalog import CONTRACT_VERSION
    from datalayer.models import Capture, CaptureAsset, Property
    from datalayer.publication_authorization import authorize

    title = f"Publicación sintética {phase}"
    property = Property.objects.create(title=title, operation="sale", kind="house", advisor=advisor)
    capture = Capture.objects.create(owner=owner, advisor=advisor, property=property,
                                     status="approved", verified_at=timezone.now(), data={"title": title})
    CaptureAsset.objects.bulk_create([
        CaptureAsset(capture=capture, request_id=uuid.uuid4(), kind="photo", file=photo,
                     content_type="image/png", position=position, size=size)
        for position in range(5)
    ])
    authorize(capture, advisor.user, True)
    capture.save(update_fields=["publication_authorization"])
    browser = Client()
    browser.force_login(owner)
    response = browser.post(f"/api/capture/requests/{capture.pk}", {
        "action": "accept", "accepted": True, "revision": capture.revision, "version": CONTRACT_VERSION,
    }, content_type="application/json")
    assert response.status_code == 200, response.content
    assert response.json()["publication_authorization"]["state"] == "queued"
    return capture


def publication_jobs(capture):
    from procrastinate.contrib.django.models import ProcrastinateJob

    return ProcrastinateJob.objects.filter(task_name="publish_authorized_capture",
                                          args={"capture_id": str(capture.pk)})


def assert_publication(capture, *, published):
    capture.refresh_from_db()
    assert capture.status == ("published" if published else "accepted")
    assert capture.property.published is published
    assert capture.publication_authorization["state"] == ("published" if published else "queued")
    assert Client().get(f"/api/properties/{capture.property_id}").status_code == (200 if published else 404)
    assert capture.agreements.count() == 1
    names = ["publication_published", "automatic_publication"]
    events = capture.events.filter(action__in=names).values_list("action", flat=True)
    assert Counter(events) == Counter(names if published else [])
    notices = capture.deliveries.filter(subject__in=["Captación: Propiedad publicada", "Tu propiedad ya está publicada"])
    assert Counter(notices.values_list("channel", flat=True)) == (
        Counter(["email", "telegram", "whatsapp"]) if published else Counter()
    )


def cut_worker(root, phase, capture):
    marker = root / phase
    with worker(root, phase, str(capture.pk), marker, module=MODULE) as interrupted:
        wait_for(marker.exists, interrupted, limit=20)
        assert publication_jobs(capture).get().status == "doing"
        assert_publication(capture, published=phase == "after")
        interrupted.kill()
        assert interrupted.wait(timeout=5) == -signal.SIGKILL
    return timezone.now()


def verify_recovery(root, cases, cut_at):
    from procrastinate.contrib.django.models import ProcrastinateEvent

    expected = {"before": ["failed", "succeeded"], "after": ["failed"]}

    def statuses(phase):
        return sorted(publication_jobs(cases[phase]).values_list("status", flat=True))

    def check_progress():
        current = {phase: statuses(phase) for phase in cases}
        if ["doing"] in current.values():
            deadline = cut_at + timedelta(seconds=30)
            swept = ProcrastinateEvent.objects.filter(job__task_name="maintain_captures", job__status="succeeded",
                                                       type="started", at__gte=deadline).exists()
            if swept:
                current = {phase: statuses(phase) for phase in cases}
                if ["doing"] in current.values():
                    raise AssertionError(f"El mantenimiento dejó trabajos interrumpidos en curso: {current}")
        return current == expected

    started = monotonic()
    with worker(root, "normal", str(cases["before"].pk), root / "recovery", module=MODULE) as recovered:
        wait_for(check_progress, recovered, limit=175)
        elapsed = monotonic() - started
    for capture in cases.values():
        assert_publication(capture, published=True)
    print(f"Ambos cortes recuperados en {elapsed:.2f} s desde el reinicio, con una publicación y tres avisos por solicitud")


def main():
    identity = f"maia-publication-worker-{uuid.uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory(prefix="maia-publication-worker-") as directory:
        root = Path(directory)
        with disposable_database(identity, DATABASE) as (_, dsn):
            os.environ.update(
                PYTHON_DOTENV_DISABLED="1", DJANGO_SETTINGS_MODULE="maia.settings", DATABASE_URL=dsn,
                CAPTURE_MEDIA_ROOT=str(root / "media"), DJANGO_ALLOWED_HOSTS="testserver",
                DJANGO_DEBUG="true", DJANGO_SECRET_KEY="synthetic-publication-worker-secret",
                CAPTURE_EMAIL_PROVIDER="django", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                TELEGRAM_BOT_TOKEN="", WHATSAPP_ACCESS_TOKEN="", PHONE_VERIFICATION_SIMULATED="true",
            )
            django.setup()
            require_lab()
            call_command("migrate", verbosity=0, interactive=False)
            from datalayer.models import Advisor, User

            now = timezone.now()
            owner = User.objects.create_user("owner@publication-worker.invalid", email_verified_at=now,
                                             phone="+523312348888", verified_phone="+523312348888",
                                             phone_verified_at=now, phone_verification_simulated=True)
            staff = User.objects.create_user("staff@publication-worker.invalid", is_staff=True)
            advisor = Advisor.objects.create(name="Asesor de prueba", user=staff)
            png = BytesIO()
            Image.new("RGB", (80, 48), "green").save(png, "PNG")
            image = png.getvalue()
            photo = default_storage.save("capture/publication-worker.png", ContentFile(image))
            cases = {}
            for phase in ("before", "after"):
                capture = queue_publication(phase, owner, advisor, photo, len(image))
                cases[phase] = capture
                cut_at = cut_worker(root, phase, capture)
            verify_recovery(root, cases, cut_at)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--worker":
        run_worker(*sys.argv[2:])
    else:
        main()
