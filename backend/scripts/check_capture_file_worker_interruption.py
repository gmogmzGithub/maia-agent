"""Rehearse SIGKILL before and after a capture-file removal in a disposable queue."""

import os
import signal
import subprocess
import sys
import tempfile
import uuid
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

import django
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command, execute_from_command_line
from django.test import Client, override_settings
from django.utils import timezone
from PIL import Image

from scripts.check_restore_preflight import disposable_database

DATABASE = "maia_photo_worker"


def require_lab():
    assert settings.DATABASES["default"]["NAME"] == DATABASE
    assert settings.DATABASES["default"]["HOST"] == "127.0.0.1"


def run_worker(phase, retired, marker):
    django.setup()
    require_lab()
    original_delete = FileSystemStorage.delete

    def suspend_delete(storage, name):
        if phase == "normal" or name != retired:
            return original_delete(storage, name)
        if phase == "after":
            original_delete(storage, name)
        Path(marker).touch()
        Event().wait()

    with patch.object(FileSystemStorage, "delete", suspend_delete):
        execute_from_command_line([
            "manage.py", "procrastinate", "worker", "--queues=notifications", "--concurrency=1",
        ])


@contextmanager
def worker(root, phase, retired, marker, *, module="scripts.check_capture_file_worker_interruption"):
    with (root / f"worker-{marker.name}-{phase}.log").open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", module, "--worker", phase, retired, str(marker)],
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def wait_for(condition, process, *, limit):
    deadline = monotonic() + limit
    while not condition():
        assert process.poll() is None, f"Worker terminó con código {process.returncode}"
        assert monotonic() < deadline, "La cola no alcanzó el estado esperado"
        sleep(0.2)


def check_cut(root, phase, owner):
    from procrastinate.contrib.django.models import ProcrastinateJob

    from datalayer.capture_assets import rotate, upload
    from datalayer.captures import save_draft

    capture = save_draft(owner, {"title": f"Foto sintética {phase}"}, uuid.uuid4(), 0)
    source = BytesIO()
    Image.new("RGB", (24, 12), "green").save(source, "PNG")
    capture = upload(owner, capture.pk, "photo", uuid.uuid4(),
                     SimpleUploadedFile("foto.png", source.getvalue()))
    asset = capture.assets.get()
    retired = asset.file.name
    capture = rotate(owner, capture.pk, asset.pk, capture.revision)
    asset.refresh_from_db()
    with asset.file.open("rb") as stream:
        expected = stream.read()
    jobs = ProcrastinateJob.objects.filter(task_name="remove_capture_file", args={"name": retired})
    marker = root / phase
    with worker(root, phase, retired, marker) as interrupted:
        wait_for(marker.exists, interrupted, limit=20)
        assert jobs.get().status == "doing"
        assert asset.file.storage.exists(retired) == (phase == "before")
        interrupted.kill()
        assert interrupted.wait(timeout=5) == -signal.SIGKILL

    started = monotonic()
    with worker(root, "normal", retired, marker) as recovered:
        wait_for(lambda: jobs.filter(status="succeeded").exists(), recovered, limit=175)
        elapsed = monotonic() - started
    assert sorted(jobs.values_list("status", flat=True)) == ["failed", "succeeded"]
    assert not asset.file.storage.exists(retired)
    with override_settings(ALLOWED_HOSTS=["testserver"]):
        caller = Client()
        caller.force_login(owner)
        url = f"/api/capture/assets/{asset.pk}"
        response = caller.get(url)
        assert response.status_code == 200
        assert b"".join(response.streaming_content) == expected
        assert Client().get(url).status_code == 404
    print(f"Corte {phase}: un retiro completado, foto vigente intacta, {elapsed:.2f} s desde el reinicio")


def main():
    identity = f"maia-photo-worker-{uuid.uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory(prefix="maia-photo-worker-") as directory:
        root = Path(directory)
        with disposable_database(identity, DATABASE) as (_, dsn):
            os.environ.update(
                PYTHON_DOTENV_DISABLED="1", DJANGO_SETTINGS_MODULE="maia.settings",
                DATABASE_URL=dsn, CAPTURE_MEDIA_ROOT=str(root / "media"),
            )
            django.setup()
            require_lab()
            call_command("migrate", verbosity=0, interactive=False)
            from datalayer.models import User

            owner = User.objects.create_user(
                "owner@photo-worker.invalid", email_verified_at=timezone.now()
            )
            for phase in ("before", "after"):
                check_cut(root, phase, owner)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--worker":
        run_worker(*sys.argv[2:])
    else:
        main()
