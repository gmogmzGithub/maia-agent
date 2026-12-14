from datetime import timedelta

import pytest
from django.utils import timezone

from datalayer.easybroker import sync
from datalayer.models import AccountThrottle
from tests.test_easybroker import connection, detail, drain, status  # noqa: F401
from tests.test_easybroker import team as team

pytestmark = pytest.mark.django_db(transaction=True)


def unlock():
    AccountThrottle.objects.filter(key="easybroker-global").update(
        started_at=timezone.now() - timedelta(seconds=1)
    )


def test_sync_respects_shared_rate_limit_before_claiming_provider_work(team):
    conn = connection(team)
    run = conn.runs.get()
    AccountThrottle.objects.create(
        key="easybroker-global", started_at=timezone.now() + timedelta(minutes=1)
    )
    assert sync.claim(run.pk) is None
    run.refresh_from_db()
    assert run.status == "queued"
    sync.maintain()
    unlock()
    assert sync.claim(run.pk) is not None


def test_continuity_without_known_listing_cannot_reconnect_by_assumption(team):
    conn = connection(team)
    conn.continuity_verified = False
    conn.save()
    run = conn.runs.get()
    batch = sync.claim(run.pk)
    assert batch.kind == "continuity" and batch.target is None
    with pytest.raises(sync.BatchError, match="continuity_failed"):
        sync.accept(batch, None)
    sync.fail(batch, "not_found")
    run.refresh_from_db()
    conn.refresh_from_db()
    assert run.status == "failed" and conn.error_code == "continuity_failed"


def test_continuity_requires_same_known_public_identity(team):
    conn = connection(team)
    listing = drain(conn, detail())
    conn.continuity_verified = False
    conn.save()
    run = sync.request_sync(conn.pk)
    unlock()
    batch = sync.claim(run.pk)
    assert batch.target == listing.public_id
    with pytest.raises(sync.BatchError):
        sync.accept(batch, {"public_id": "OTHER"})
    sync.accept(batch, {"public_id": listing.public_id})
    conn.refresh_from_db()
    assert conn.continuity_verified


def test_repeated_page_and_duplicate_items_cannot_expand_or_loop_sync(team):
    conn = connection(team)
    run = conn.runs.get()
    batch = sync.claim(run.pk)
    entry = status(detail())
    sync.accept(batch, ([entry, entry], 2))
    run.refresh_from_db()
    assert len(run.checkpoint["pending"]) == 1
    run.checkpoint = {**run.checkpoint, "pending": [], "next_page": 2}
    run.save()
    unlock()
    batch = sync.claim(run.pk)
    with pytest.raises(sync.BatchError, match="repeated_page"):
        sync.accept(batch, ([entry], 3))


def test_empty_checkpoint_finishes_without_another_provider_request(team):
    conn = connection(team)
    run = conn.runs.get()
    run.checkpoint = {**run.checkpoint, "next_page": None}
    run.save()
    batch = sync.claim(run.pk)
    assert batch.kind == "finish"
    sync.accept(batch, None)
    run.refresh_from_db()
    assert run.status == "complete"
    assert sync.claim(run.pk) is None
