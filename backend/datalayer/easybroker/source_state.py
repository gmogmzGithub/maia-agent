"""Freshness and review transitions of an offer's chosen EasyBroker source."""

from datetime import timedelta

from django.utils import timezone

from datalayer.models import PropertyEvent

REVIEW_FLAGS = {
    "review_required": False,
    "source_block": False,
    "disconnected": False,
    "compatible": True,
}


def record_event(offer, action, *, actor=None, run=None, listing=None, reason="", before=None):
    source = (
        {
            "connection_id": str(listing.connection_id),
            "listing_id": str(listing.pk),
            "revision": listing.revision,
        }
        if listing
        else {}
    )
    if run:
        source.update(run_id=str(run.pk), initiator_email=run.initiator_email)
    return PropertyEvent.objects.create(
        property=offer,
        actor=actor,
        actor_email=actor.email if actor else "",
        actor_kind="human" if actor else "process",
        action=action,
        reason=reason,
        source=source,
        snapshot={
            "before": before,
            "price": str(offer.price) if offer.price is not None else None,
            "currency": offer.currency,
            "published": offer.published,
        },
    )


def freshness_cutoff(now=None):
    return (now or timezone.now()) - timedelta(hours=24)


def checked_recently(listing):
    return bool(listing.checked_at and listing.checked_at > freshness_cutoff())


def observation_is_current(listing, connection):
    return (
        connection.enabled
        and listing.status == "published"
        and listing.checked_generation == connection.generation
    )


def primary_is_current(link):
    listing = link.listing
    return (
        link.active
        and link.role == "primary"
        and listing.connection.continuity_verified
        and observation_is_current(listing, listing.connection)
        and checked_recently(listing)
    )


def needs_review(policy):
    return any(getattr(policy, field) != expected for field, expected in REVIEW_FLAGS.items())


def approve_review(policy, source_revision):
    for field, value in REVIEW_FLAGS.items():
        setattr(policy, field, value)
    policy.approved_revision = source_revision
    policy.public_version += 1
    policy.save()


def hide(offer, policy, *, reason, run=None, listing=None, actor=None):
    from datalayer.inventory import notify_unpublished

    was_published = offer.published
    offer.published = False
    offer.save(update_fields=["published", "updated_at"])
    policy.public_version += 1
    policy.save()
    if was_published:
        record_event(offer, "source_hidden", actor=actor, run=run, listing=listing, reason=reason)
        notify_unpublished(offer, was_published)


def require_review(offer, policy, *, reason, disconnected=False, **evidence):
    policy.review_required = True
    if disconnected:
        policy.disconnected = True
    hide(offer, policy, reason=reason, **evidence)


def recover_expiry(offer, policy, listing, *, run=None):
    if not policy.expired or not primary_is_current(policy.primary_link):
        return
    policy.expired = False
    if policy.publish_requested and not policy.manual_block and not needs_review(policy) and not offer.withdrawn_at:
        offer.published = True
        offer.save(update_fields=["published", "updated_at"])
        record_event(offer, "source_recovered", run=run, listing=listing, reason="fresh_again")
