"""S3 SDK-shaped failures cross the authenticated HTTP boundary safely."""

import uuid
from io import BytesIO

import boto3
import pytest
from botocore.stub import Stubber
from django.test import Client

from datalayer import captures
from tests.test_capture import owner as owner

pytestmark = pytest.mark.django_db(transaction=True)


def test_s3_error_never_exposes_provider_diagnostics_in_response_or_logs(
    owner,
    settings,
    monkeypatch,
    caplog,
):
    settings.CAPTURE_VIDEO_BUCKET = "test-bucket"
    settings.CAPTURE_VIDEO_S3_ENDPOINT = "https://storage.example.test"
    provider = boto3.client(
        "s3",
        region_name="us-east-1",
        endpoint_url=settings.CAPTURE_VIDEO_S3_ENDPOINT,
        aws_access_key_id="test-only",
        aws_secret_access_key="test-only",
    )
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: provider)
    capture = captures.save_draft(owner, {}, uuid.uuid4(), 0)
    video = capture.videos.create(status="ready")
    secret = "private-provider-detail-credential-do-not-log"
    with Stubber(provider) as stubber:
        stubber.add_client_error(
            "get_object",
            service_error_code="AccessDenied",
            service_message=secret,
            http_status_code=403,
            expected_params={
                "Bucket": "test-bucket",
                "Key": f"capture-videos/ready/{video.pk}.mp4",
            },
        )
        browser = Client()
        browser.force_login(owner)
        response = browser.get(f"/api/capture/videos/{video.pk}")
        assert response.status_code == 503
        stubber.assert_no_pending_responses()
    assert secret not in response.content.decode()
    assert secret not in caplog.text


@pytest.mark.parametrize(
    "requested,expected,content,content_range",
    [
        ("", 200, b"abcdef", None),
        ("bytes=2-4", 206, b"cde", "bytes 2-4/6"),
    ],
)
def test_s3_sdk_stream_preserves_private_access_and_range_headers(
    owner,
    settings,
    monkeypatch,
    requested,
    expected,
    content,
    content_range,
):
    settings.CAPTURE_VIDEO_BUCKET = "test-bucket"
    settings.CAPTURE_VIDEO_S3_ENDPOINT = "https://storage.example.test"
    provider = boto3.client(
        "s3",
        region_name="us-east-1",
        endpoint_url=settings.CAPTURE_VIDEO_S3_ENDPOINT,
        aws_access_key_id="test-only",
        aws_secret_access_key="test-only",
    )
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: provider)
    capture = captures.save_draft(owner, {}, uuid.uuid4(), 0)
    video = capture.videos.create(status="ready")
    params = {"Bucket": "test-bucket", "Key": f"capture-videos/ready/{video.pk}.mp4"}
    if requested:
        params["Range"] = requested
    result = {"Body": BytesIO(content), "ContentLength": len(content)}
    if content_range:
        result["ContentRange"] = content_range
    with Stubber(provider) as stubber:
        stubber.add_response("get_object", result, params)
        assert Client().get(f"/api/capture/videos/{video.pk}").status_code == 404
        browser = Client()
        browser.force_login(owner)
        response = browser.get(f"/api/capture/videos/{video.pk}", HTTP_RANGE=requested)
        assert response.status_code == expected
        assert b"".join(response.streaming_content) == content
        assert response["Cache-Control"] == "private, no-store"
        assert response["Content-Length"] == str(len(content))
        assert response.get("Content-Range") == content_range
        stubber.assert_no_pending_responses()


def test_s3_invalid_range_returns_416_without_claiming_the_video_is_missing(
    owner,
    settings,
    monkeypatch,
):
    settings.CAPTURE_VIDEO_BUCKET = "test-bucket"
    settings.CAPTURE_VIDEO_S3_ENDPOINT = "https://storage.example.test"
    provider = boto3.client(
        "s3",
        region_name="us-east-1",
        endpoint_url=settings.CAPTURE_VIDEO_S3_ENDPOINT,
        aws_access_key_id="test-only",
        aws_secret_access_key="test-only",
    )
    monkeypatch.setattr(boto3, "client", lambda *args, **kwargs: provider)
    capture = captures.save_draft(owner, {}, uuid.uuid4(), 0)
    video = capture.videos.create(status="ready")
    with Stubber(provider) as stubber:
        stubber.add_client_error(
            "get_object", service_error_code="InvalidRange", http_status_code=416
        )
        browser = Client()
        browser.force_login(owner)
        response = browser.get(f"/api/capture/videos/{video.pk}", HTTP_RANGE="bytes=999999-")
        assert response.status_code == 416
        stubber.assert_no_pending_responses()
