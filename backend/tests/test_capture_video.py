import shutil
import subprocess
import uuid
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone

from datalayer import capture_video, capture_video_storage, captures, inventory
from datalayer.models import Capture, CaptureAgreement, User
from worker import capture_video as video_worker


@pytest.fixture
def owner(db):
    return User.objects.create_user(
        "video-owner@example.com", phone="+523312345678", email_verified_at=timezone.now()
    )


@pytest.fixture
def s3(settings, monkeypatch):
    settings.CAPTURE_VIDEO_BUCKET = "test"

    class Bucket:
        objects = {}
        signed = {}

        def put_object(self, *, Key, Body, **kwargs):
            self.objects[Key] = Body.read()

        def download_file(self, bucket, key, destination):
            Path(destination).write_bytes(self.objects[key])

        def delete_objects(self, *, Delete, **kwargs):
            for obj in Delete["Objects"]:
                self.objects.pop(obj["Key"], None)
            return {}

        def generate_presigned_url(self, operation, *, Params, ExpiresIn):
            assert operation == "get_object" and ExpiresIn == 300
            assert Params["Key"] in self.objects
            url = f"https://s3.example.com/{Params['Key']}?signed={len(self.signed)}"
            self.signed[url] = (Params["Key"], timezone.now() + timedelta(seconds=ExpiresIn))
            return url

        def read_signed(self, url, at):
            key, expiry = self.signed[url]
            return self.objects.get(key) if at < expiry else None

        def get_object(self, *, Bucket, Key, Range):
            content = self.objects[Key]
            assert Range == "bytes=2-4"
            return {
                "Body": BytesIO(content[2:5]),
                "ContentRange": f"bytes 2-4/{len(content)}",
                "ContentLength": 3,
            }

    bucket = Bucket()
    monkeypatch.setattr(capture_video_storage.boto3, "client", lambda *args, **kwargs: bucket)
    return bucket


def test_video_upload_replaces_only_after_processing_and_obeys_publication(owner, s3, monkeypatch):
    previous = "https://example.com/first"
    capture = captures.save_draft(owner, {"videos": [previous]}, uuid.uuid4(), 0)
    client = Client()
    client.force_login(owner)
    path = f"/api/capture/requests/{capture.pk}/upload"

    def upload(content):
        response = client.post(
            path,
            {
                "kind": "video",
                "file": SimpleUploadedFile("demo.mov", content),
                "request_id": uuid.uuid4(),
                "revision": capture.revision,
            },
        )
        assert response.status_code == 200
        assert response.json()["data"]["videos"] == [previous]
        assert response.json()["video"]["state"] == "pending"
        return response.json()["video"]["attempt_id"]

    def transcode(source, target):
        if source.read_bytes() == b"invalid":
            raise ValueError("Video inválido")
        target.write_bytes(b"mp4")

    monkeypatch.setattr(video_worker, "transcode", transcode)
    failed_id = upload(b"invalid")
    video_worker.maintain()
    capture.refresh_from_db()
    assert capture.data["videos"] == [previous]
    assert capture_video.projection(capture)["error"] == "Video inválido"
    assert all(failed_id not in key for key in s3.objects)

    video_id = upload(b"original")
    video_worker.maintain()
    capture.refresh_from_db()
    assert capture.data["videos"] == []
    assert list(s3.objects.values()) == [b"mp4"]
    url = capture_video.projection(capture)["url"]
    assert url == capture_video.video_url(video_id)
    assert client.get(url).status_code == 302
    outsider = Client()
    assert outsider.get(url).status_code == 404

    capture.data.update({"municipality": "Zapopan", "neighborhood": "Centro", "price": "1000000"})
    captures.sync_property(capture)
    assert capture.property.details["capture_video"] == url
    capture.status = "published"
    capture.save()
    capture.property.published = True
    capture.property.save(update_fields=["published"])
    now = timezone.now()
    agreement = CaptureAgreement.objects.create(
        capture=capture,
        version="test",
        text="test",
        accepted_by=owner,
        accepted_at=now,
        expires_at=now + timedelta(days=1),
    )
    issued = outsider.get(url)
    assert issued.status_code == 302
    signed_url = issued["Location"]
    expires = s3.signed[signed_url][1]

    agreement.expires_at = now - timedelta(seconds=1)
    agreement.save(update_fields=["expires_at"])
    assert outsider.get(url).status_code == 404
    assert client.get(url).status_code == 302
    agreement.expires_at = now + timedelta(days=1)
    agreement.save(update_fields=["expires_at"])
    assert outsider.get(url).status_code == 302

    inventory.set_publication(capture.property_id, False)
    assert outsider.get(url).status_code == 404
    assert client.get(url).status_code == 302
    assert s3.read_signed(signed_url, expires - timedelta(seconds=1)) == b"mp4"
    assert s3.read_signed(signed_url, expires) is None


def test_legacy_links_survive_unrelated_edits_but_cannot_expand(owner):
    links = ["https://example.com/one", "https://example.com/two"]
    capture = Capture.objects.create(owner=owner, data={"videos": links})
    capture = captures.save_draft(owner, {"title": "Editado", "videos": links}, capture.pk, 0)
    assert capture.data["videos"] == links
    with pytest.raises(ValueError, match="un solo video"):
        captures.save_draft(owner, {"videos": [*links, "https://example.com/three"]}, capture.pk, 1)
    capture = capture_video.set_link(owner, capture.pk, capture.revision, [links[1]])
    assert capture.data["videos"] == [links[1]]


def test_private_s3_endpoint_streams_a_requested_range(owner, settings, s3):
    settings.CAPTURE_VIDEO_S3_ENDPOINT = "http://garage:3900"
    capture = Capture.objects.create(owner=owner)
    row = capture.videos.create(status="ready")

    s3.objects[f"capture-videos/ready/{row.pk}.mp4"] = b"01234567"
    client = Client()
    client.force_login(owner)
    result = client.get(capture_video.video_url(row.pk), HTTP_RANGE="bytes=2-4")
    assert result.status_code == 206
    assert result["Content-Range"] == "bytes 2-4/8"
    assert result["Content-Length"] == "3"
    assert b"".join(result.streaming_content) == b"234"


def test_cancel_during_transcode_keeps_previous_video_and_retires_objects(owner, s3):
    previous = "https://example.com/first"
    capture = captures.save_draft(owner, {"videos": [previous]}, uuid.uuid4(), 0)
    attempt = uuid.uuid4()
    capture_video.upload(
        owner,
        capture.pk,
        capture.revision,
        attempt,
        SimpleUploadedFile("demo.mov", b"input"),
    )

    def transcode(source, output):
        assert source.read_bytes() == b"input"
        capture_video.cancel(owner, capture.pk, attempt)
        output.write_bytes(b"mp4")

    capture_video.maintain(transcode)
    capture.refresh_from_db()
    assert capture.data["videos"] == [previous]
    assert capture_video.projection(capture)["url"] is None
    assert s3.objects == {}


def test_repeated_cancellation_keeps_a_newer_upload_and_the_ready_video(owner, s3):
    capture = Capture.objects.create(owner=owner)
    previous = capture.videos.create(status="ready")
    first, second = uuid.uuid4(), uuid.uuid4()
    for attempt in (first, second):
        capture_video.upload(owner, capture.pk, capture.revision, attempt, SimpleUploadedFile("demo.mp4", b"input"))
        capture_video.cancel(owner, capture.pk, first)
    assert capture.videos.get(pk=first).status == "removed"
    assert capture.videos.get(pk=second).status == "pending"
    assert capture_video.projection(capture)["url"] == capture_video.video_url(previous.pk)


def test_transient_storage_error_leaves_the_attempt_pending_for_retry(owner, s3, monkeypatch):
    capture = Capture.objects.create(owner=owner)
    capture_video.upload(
        owner,
        capture.pk,
        capture.revision,
        uuid.uuid4(),
        SimpleUploadedFile("demo.mp4", b"input"),
    )
    download = s3.download_file

    def unavailable(*args):
        raise OSError("temporary disconnect")

    monkeypatch.setattr(s3, "download_file", unavailable)
    capture_video.maintain(lambda source, output: output.write_bytes(b"mp4"))
    assert capture_video.projection(capture)["state"] == "pending"
    monkeypatch.setattr(s3, "download_file", download)
    capture_video.maintain(lambda source, output: output.write_bytes(b"mp4"))
    assert capture_video.projection(capture)["state"] == "ready"
    assert list(s3.objects.values()) == [b"mp4"]


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required"
)
@pytest.mark.parametrize("extension", ["mp4", "mov", "webm"])
def test_transcode_common_formats_and_preserve_portrait(tmp_path, extension):
    source, output = tmp_path / f"source.{extension}", tmp_path / "output.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=green:s=180x320:r=10",
            "-t",
            "1",
            str(source),
        ],
        check=True,
    )
    video_worker.transcode(source, output)
    stream = video_worker.probe(output)["streams"][0]
    assert (stream["width"], stream["height"]) == (180, 320)
    assert output.stat().st_size < capture_video.MAX_OUTPUT


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg required"
)
@pytest.mark.parametrize("seconds", [119, 120, 121])
def test_video_duration_limit(tmp_path, seconds):
    source, output = tmp_path / "source.mp4", tmp_path / "output.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=32x32:r=1",
            "-t",
            str(seconds),
            str(source),
        ],
        check=True,
    )
    if seconds <= 120:
        video_worker.transcode(source, output)
        assert float(video_worker.probe(output)["streams"][0]["duration"]) == seconds
    else:
        with pytest.raises(ValueError, match="máximo dos minutos"):
            video_worker.transcode(source, output)
