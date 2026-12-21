import uuid
from io import BytesIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from pypdf import PdfWriter

from datalayer import capture_assets, capture_video
from datalayer.capture_media import MAX_UPLOAD, normalize_upload
from datalayer.captures import save_draft
from tests.test_capture import draft  # noqa: F401
from tests.test_capture import owner as owner
from tests.test_capture_video import s3 as s3  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def test_pdf_plans_are_validated_for_page_count_encryption_and_size():
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    raw = BytesIO()
    writer.write(raw)
    content, mime, ext = normalize_upload(SimpleUploadedFile("plan.pdf", raw.getvalue()), "plan")
    assert mime == "application/pdf" and ext == "pdf" and content.read().startswith(b"%PDF-")
    writer.encrypt("private-password")
    encrypted = BytesIO()
    writer.write(encrypted)
    with pytest.raises(ValueError, match="leer este plano"):
        normalize_upload(SimpleUploadedFile("plan.pdf", encrypted.getvalue()), "plan")
    with pytest.raises(ValueError, match="leer este plano"):
        normalize_upload(SimpleUploadedFile("plan.pdf", b"%PDF-invalid"), "plan")
    empty = BytesIO()
    PdfWriter().write(empty)
    with pytest.raises(ValueError, match="leer este plano"):
        normalize_upload(SimpleUploadedFile("plan.pdf", empty.getvalue()), "plan")
    large = SimpleUploadedFile("plan.pdf", raw.getvalue())
    large.size = 20 * 1024 * 1024 + 1
    with pytest.raises(ValueError, match="20 MB"):
        normalize_upload(large, "plan")
    large.size = MAX_UPLOAD + 1
    with pytest.raises(ValueError, match="procesar"):
        normalize_upload(large, "photo")


def test_transparent_images_are_flattened_without_metadata():
    from PIL import Image

    raw = BytesIO()
    Image.new("RGBA", (60, 40), (255, 0, 0, 0)).save(raw, "PNG")
    data, _, _ = normalize_upload(SimpleUploadedFile("transparent.png", raw.getvalue()), "photo")
    with Image.open(data) as image:
        assert image.mode == "RGB" and image.getpixel((0, 0)) == (255, 255, 255)


@pytest.mark.parametrize(
    "name,size,configured",
    [
        ("video.exe", 10, True),
        ("video.mp4", 0, True),
        ("video.mp4", capture_video.MAX_INPUT + 1, True),
        ("video.mp4", 10, False),
    ],
)
def test_video_upload_validates_input_before_storage(owner, settings, name, size, configured):
    settings.CAPTURE_VIDEO_BUCKET = "test" if configured else ""
    capture = save_draft(owner, {}, uuid.uuid4(), 0)
    upload = SimpleUploadedFile(name, b"not-video")
    upload.size = size
    with pytest.raises(ValueError):
        capture_video.upload(owner, capture.pk, capture.revision, uuid.uuid4(), upload)
    assert not capture.videos.exists()


@pytest.mark.parametrize("size", [capture_video.MAX_INPUT - 1, capture_video.MAX_INPUT])
def test_video_upload_accepts_both_sizes_through_the_limit(owner, s3, size):
    capture = save_draft(owner, {}, uuid.uuid4(), 0)
    upload = SimpleUploadedFile("video.mp4", b"simulated undersized stream")
    upload.size = size
    saved = capture_video.upload(owner, capture.pk, capture.revision, uuid.uuid4(), upload)
    assert capture_video.projection(saved)["state"] == "pending"


def test_video_retries_are_idempotent_and_parallel_upload_requires_cancellation(owner, s3):
    capture = save_draft(owner, {}, uuid.uuid4(), 0)
    request = uuid.uuid4()

    def upload():
        return SimpleUploadedFile("video.mp4", b"test-video-content")

    capture = capture_video.upload(owner, capture.pk, capture.revision, request, upload())
    assert (
        capture_video.upload(owner, capture.pk, capture.revision, request, upload()).videos.count()
        == 1
    )
    with pytest.raises(ValueError, match="carga actual"):
        capture_video.upload(owner, capture.pk, capture.revision, uuid.uuid4(), upload())
    with pytest.raises(ValueError):
        capture_video.set_link(
            owner,
            capture.pk,
            capture.revision,
            [] * 2 + ["https://example.test/one", "https://example.test/two"],
        )
    with pytest.raises(ValueError):
        capture_video.apply_link_change(
            capture, ["https://example.test/one", "https://example.test/two"]
        )
    capture_video.cancel(owner, capture.pk, request)
    assert capture_video.projection(capture)["attempt_id"] is None


def test_asset_contract_rejects_invalid_kind_and_preserves_files_on_bad_order(owner):
    capture = draft(owner, photos=1)
    with pytest.raises(ValueError, match="Archivo inválido"):
        capture_assets.upload(owner, capture.pk, "unknown", uuid.uuid4(), None)
    for invalid in [None, [], ["wrong-id"]]:
        with pytest.raises(ValueError, match="Orden inválido"):
            capture_assets.reorder(owner, capture.pk, invalid, capture.revision)
    assert capture.assets.count() == 1
