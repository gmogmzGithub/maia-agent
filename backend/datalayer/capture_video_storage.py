"""Private original and optimized objects for the video of a capture."""

from dataclasses import dataclass
from typing import BinaryIO

import boto3
from botocore.config import Config
from django.conf import settings


@dataclass(frozen=True)
class VideoStream:
    body: BinaryIO
    size: int
    content_range: str | None


def _original_key(video_id):
    return f"capture-videos/original/{video_id}"


def _optimized_key(video_id):
    return f"capture-videos/ready/{video_id}.mp4"


class VideoStorage:
    def __init__(self):
        self.bucket = settings.CAPTURE_VIDEO_BUCKET
        if not self.bucket:
            raise ValueError("La carga de videos aún no está disponible. Puedes agregar un enlace.")
        self.endpoint = settings.CAPTURE_VIDEO_S3_ENDPOINT
        self.client = boto3.client(
            "s3",
            region_name=settings.CAPTURE_VIDEO_REGION or None,
            endpoint_url=self.endpoint or None,
            config=Config(
                signature_version="s3v4",
                connect_timeout=5,
                read_timeout=60,
                request_checksum_calculation="when_required" if self.endpoint else "when_supported",
                s3={"addressing_style": "path"} if self.endpoint else {},
            ),
        )

    def save_original(self, video_id, body, size):
        self.client.put_object(
            Bucket=self.bucket,
            Key=_original_key(video_id),
            Body=body,
            ContentLength=size,
            ContentType="application/octet-stream",
        )

    def download_original(self, video_id, path):
        self.client.download_file(self.bucket, _original_key(video_id), str(path))

    def save_optimized(self, video_id, path):
        with path.open("rb") as body:
            self.client.put_object(
                Bucket=self.bucket,
                Key=_optimized_key(video_id),
                Body=body,
                ContentLength=path.stat().st_size,
                ContentType="video/mp4",
                CacheControl="private, no-store",
            )

    def clean(self, video_id, *, keep_optimized):
        objects = [{"Key": _original_key(video_id)}]
        if not keep_optimized:
            objects.append({"Key": _optimized_key(video_id)})
        result = self.client.delete_objects(
            Bucket=self.bucket, Delete={"Objects": objects, "Quiet": True}
        )
        return not result.get("Errors")

    def playback(self, video_id, byte_range):
        key = _optimized_key(video_id)
        if self.endpoint:
            params = {"Range": byte_range} if byte_range else {}
            result = self.client.get_object(Bucket=self.bucket, Key=key, **params)
            return VideoStream(result["Body"], result["ContentLength"], result.get("ContentRange"))
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key, "ResponseCacheControl": "private, no-store"},
            ExpiresIn=300,
        )
