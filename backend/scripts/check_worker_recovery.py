"""Kill and replace the real worker in the isolated Compose lab."""

import os
import signal
import socketserver
import subprocess
import sys
from collections import Counter
from threading import Event, Lock, Thread
from time import monotonic, sleep

import django
from django.conf import settings
from django.db import transaction
from django.test import Client

SAFE = "safe@maia-e2e.invalid"
BEFORE = "before@maia-e2e.invalid"
AFTER = "after@maia-e2e.invalid"


class Provider(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), SMTP)
        self.lock = Lock()
        self.received = Counter()
        self.accepted = Counter()
        self.interrupt = Event()

    def receive(self, recipient):
        with self.lock:
            self.received[recipient] += 1
            first = self.received[recipient] == 1
            if recipient != BEFORE or not first:
                self.accepted[recipient] += 1
        return first and recipient in {BEFORE, AFTER}


class SMTP(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"220 maia-e2e\r\n")
        recipient = None
        while line := self.rfile.readline():
            command = line.split(maxsplit=1)[0].upper()
            if command == b"RCPT":
                recipient = line.split(b"<", 1)[1].split(b">", 1)[0].decode()
            if command == b"DATA":
                self.wfile.write(b"354 End with dot\r\n")
                while payload := self.rfile.readline():
                    if payload == b".\r\n":
                        break
                if not payload:
                    return
                if self.server.receive(recipient):
                    self.server.interrupt.wait(15)
                    return
            if command == b"QUIT":
                self.wfile.write(b"221 Closing\r\n")
                return
            self.wfile.write(b"250 OK\r\n")


def worker(port):
    return subprocess.Popen(
        [sys.executable, "manage.py", "procrastinate", "worker", "--concurrency=3"],
        env={
            **os.environ,
            "EMAIL_BACKEND": "django.core.mail.backends.smtp.EmailBackend",
            "EMAIL_HOST": "127.0.0.1",
            "EMAIL_PORT": str(port),
            "EMAIL_USE_TLS": "false",
            "DEFAULT_FROM_EMAIL": "sender@maia-e2e.invalid",
        },
    )


def wait_until(probe, expected, *, timeout, process):
    deadline = monotonic() + timeout
    while True:
        actual = probe()
        if actual == expected:
            return
        assert process.poll() is None, f"Worker exited with {process.returncode}: {actual!r}"
        assert monotonic() < deadline, f"Expected {expected!r}, got {actual!r}"
        sleep(0.25)


def stop(process):
    if process.poll() is None:
        process.kill()
    process.wait(timeout=5)


def check(provider):
    from procrastinate.contrib.django.models import ProcrastinateJob, ProcrastinateWorker

    from datalayer.deliveries import delivery
    from datalayer.models import Capture, CaptureDelivery, User

    staff = User.objects.create_user("staff@maia-e2e.invalid", is_staff=True, crm_role="admin")
    owner = User.objects.create_user("owner@maia-e2e.invalid")
    capture = Capture.objects.create(owner=owner, status="submitted", data={"title": "Casa aislada"})
    crm = Client(HTTP_HOST="backend")
    crm.force_login(staff)
    path = f"/api/crm/captures/{capture.pk}"

    notices = {
        recipient: delivery("email", recipient, recipient, recipient, "Recovery test", capture)
        for recipient in (SAFE, BEFORE, AFTER)
    }
    jobs = {
        recipient: ProcrastinateJob.objects.get(
            task_name="deliver_capture_message", args={"delivery_id": notice.pk}
        ).pk
        for recipient, notice in notices.items()
    }

    def provider_effects():
        with provider.lock:
            return dict(provider.received), dict(provider.accepted)

    def queue_states():
        return dict(ProcrastinateJob.objects.filter(pk__in=jobs.values()).values_list("pk", "status"))

    def crm_deliveries():
        result = crm.get(path)
        assert result.status_code == 200, result.status_code
        return {row["subject"]: row for row in result.json()["deliveries"]}

    port = provider.server_address[1]
    with transaction.atomic():
        # The queue can acquire this job, but delivery cannot commit its claim yet.
        CaptureDelivery.objects.select_for_update().get(pk=notices[SAFE].pk)
        first = worker(port)
        try:
            wait_until(queue_states, dict.fromkeys(jobs.values(), "doing"), timeout=10, process=first)
            wait_until(provider_effects, ({BEFORE: 1, AFTER: 1}, {AFTER: 1}), timeout=10, process=first)
            initial = crm_deliveries()
            assert [initial[key]["status"] for key in (SAFE, BEFORE, AFTER)] == ["pending", "sending", "sending"]
        finally:
            interrupted = monotonic()
            stop(first)
            provider.interrupt.set()
        assert first.returncode == -signal.SIGKILL

    old_worker = ProcrastinateWorker.objects.get().pk
    restarted = worker(port)
    try:
        wait_until(
            lambda: ProcrastinateWorker.objects.exclude(pk=old_worker).exists(),
            True, timeout=10, process=restarted,
        )
        ready = monotonic()
        print(f"Worker replacement available after {ready - interrupted:.2f}s", flush=True)

        def visible_states():
            rows = crm_deliveries()
            return {key: (row["status"], row["attempts"], row["can_retry"], row["error_code"])
                    for key, row in rows.items()}

        wait_until(visible_states, {
            SAFE: ("sent", 1, False, ""),
            BEFORE: ("uncertain", 1, False, "interrupted_send"),
            AFTER: ("uncertain", 1, False, "interrupted_send"),
        }, timeout=110, process=restarted)
        wait_until(queue_states, dict.fromkeys(jobs.values(), "succeeded"), timeout=5, process=restarted)
        assert provider_effects() == ({SAFE: 1, BEFORE: 1, AFTER: 1}, {SAFE: 1, AFTER: 1})
        for recipient in (BEFORE, AFTER):
            response = crm.post(path, {"action": "retry_delivery", "revision": capture.revision,
                                       "delivery_id": notices[recipient].pk}, content_type="application/json")
            assert response.status_code == 422, response.status_code
        assert provider_effects() == ({SAFE: 1, BEFORE: 1, AFTER: 1}, {SAFE: 1, AFTER: 1})
        elapsed = monotonic() - ready
        assert elapsed <= 180
        print(f"Recovered and visible in {elapsed:.2f}s after availability. No duplicate sends.")
    finally:
        stop(restarted)


def main():
    django.setup()
    database = settings.DATABASES["default"]
    if (
        os.environ.get("DJANGO_SETTINGS_MODULE") != "lab_settings"
        or database["NAME"] != "maia_e2e"
        or database["HOST"] != "db"
        or settings.CAPTURE_EMAIL_PROVIDER != "django"
    ):
        raise RuntimeError("Run only in the isolated Compose lab")
    with Provider() as provider:
        thread = Thread(target=provider.serve_forever, daemon=True)
        thread.start()
        try:
            check(provider)
        finally:
            provider.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
