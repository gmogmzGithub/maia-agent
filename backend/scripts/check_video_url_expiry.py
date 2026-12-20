"""Exercise Maia's temporary video link against disposable S3-compatible storage."""

import os
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import sleep
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, build_opener
from xml.etree.ElementTree import fromstring

import django
from django.conf import settings
from django.core.management import call_command
from django.test import Client, override_settings
from django.utils import timezone

from scripts.check_restore_preflight import disposable_database, disposable_storage, seed_video


def published_video(root):
    from datalayer import captures
    from datalayer.models import CaptureAgreement, User

    owner = User.objects.create_user(
        "owner@video-expiry.invalid", email_verified_at=timezone.now()
    )
    draft = captures.save_draft(
        owner, {"title": "Video sintético", "municipality": "Zapopan",
                "neighborhood": "Centro", "price": "1000000"}, uuid.uuid4(), 0
    )
    record = {}
    seed_video(root, record, draft)
    captures.sync_property(draft)
    draft.status = "published"
    draft.save(update_fields=["property", "status"])
    draft.property.published = True
    draft.property.save(update_fields=["published"])
    now = timezone.now()
    CaptureAgreement.objects.create(
        capture=draft, version="video-expiry-lab", text="Acuerdo sintético", accepted_by=owner,
        accepted_at=now, expires_at=now + timedelta(days=1),
    )
    return draft, f"/api/capture/videos/{record['video']}"


def wait_until(instant):
    while (remaining := (instant - datetime.now(UTC)).total_seconds()) > 0:
        sleep(min(remaining, 1))


def verify_expiry(root):
    from datalayer import inventory
    from datalayer.capture_video_storage import VideoStorage

    capture, path = published_video(root)
    expected = (root / "video-backup.mp4").read_bytes()
    endpoint = urlsplit(settings.CAPTURE_VIDEO_S3_ENDPOINT)
    provider = VideoStorage().client
    public = Client()
    owner = Client()
    owner.force_login(capture.owner)
    http = build_opener(ProxyHandler({}))
    # Bind the redirect path to the real lab SDK client without exposing a private endpoint in deployment.
    with override_settings(CAPTURE_VIDEO_S3_ENDPOINT=""), patch(
        "datalayer.capture_video_storage.boto3.client", return_value=provider
    ):
        issued = public.get(path)
        assert issued.status_code == 302
        assert issued["Cache-Control"] == "private, no-store"
        url = issued["Location"]
        signed = urlsplit(url)
        assert signed.scheme == "http" and signed.netloc == endpoint.netloc
        assert signed.hostname == "127.0.0.1"
        params = parse_qs(signed.query)
        assert params["X-Amz-Expires"] == ["300"]
        issued_at = datetime.strptime(params["X-Amz-Date"][0], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        expires_at = issued_at + timedelta(seconds=300)

        def assert_download(link):
            with http.open(link, timeout=5) as response:
                assert response.status == 200
                assert response.headers["Content-Type"] == "video/mp4"
                assert response.headers["Cache-Control"] == "private, no-store"
                assert response.read() == expected

        assert_download(url)
        inventory.set_publication(capture.property_id, False)
        assert public.get(path).status_code == 404
        assert_download(url)
        print("Ficha retirada. Maia rechaza un enlace público nuevo y Garage sirve el MP4 ya autorizado")
        wait_until(expires_at - timedelta(seconds=3))
        assert_download(url)
        print("Garage todavía sirve el enlace original antes del vencimiento")
        wait_until(expires_at + timedelta(seconds=2))
        try:
            http.open(url, timeout=5).close()
        except HTTPError as error:
            with error:
                assert error.code == 400, error.code
                assert fromstring(error.read()).findtext("{*}Message") == "Bad request: Date is too old"
        else:
            raise AssertionError("Garage siguió sirviendo el enlace vencido")
        fresh = owner.get(path)
        assert fresh.status_code == 302
        assert urlsplit(fresh["Location"]).netloc == endpoint.netloc
        assert_download(fresh["Location"])
        print("Garage rechazó el enlace vencido y el propietario descargó el mismo MP4 con uno nuevo")


def main():
    identity = f"maia-video-expiry-{uuid.uuid4().hex[:12]}"
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1", DJANGO_SETTINGS_MODULE="maia.settings",
        AWS_ACCESS_KEY_ID="GK" + "b1c2" * 6, AWS_SECRET_ACCESS_KEY="b1c2" * 16,
        AWS_SESSION_TOKEN="", AWS_SECURITY_TOKEN="", AWS_EC2_METADATA_DISABLED="true",
    )
    with tempfile.TemporaryDirectory(prefix="maia-video-expiry-") as directory:
        with disposable_database(f"{identity}-db", "maia_video_expiry") as (_, dsn):
            os.environ["DATABASE_URL"] = dsn
            django.setup()
            assert settings.DATABASES["default"]["NAME"] == "maia_video_expiry"
            call_command("migrate", verbosity=0, interactive=False)
            with disposable_storage(f"{identity}-objects"), override_settings(
                ALLOWED_HOSTS=["testserver"], MEDIA_ROOT=directory
            ):
                verify_expiry(Path(directory))


if __name__ == "__main__":
    main()
