"""Current availability shared by public reads of an offer and its capture."""

from django.db.models import F, Q
from django.utils import timezone

from datalayer.models import Property


def public_inventory():
    from datalayer.easybroker.publication import eligible_imports

    return (
        Property.objects.filter(published=True, withdrawn_at__isnull=True)
        .exclude(closing_periods__period=F("commercialization_round"))
        .filter(Q(origin="local") | eligible_imports())
        .filter(
            Q(capture__isnull=True)
            | Q(
                capture__status__in=["accepted", "published"],
                capture__agreements__ended_at__isnull=True,
                capture__agreements__expires_at__gt=timezone.now(),
            )
        )
        .distinct()
    )


def capture_is_public(capture, *, requires_published_capture=False):
    if not capture.property_id:
        return False
    offers = public_inventory().filter(pk=capture.property_id, capture=capture)
    if requires_published_capture:
        offers = offers.filter(capture__status="published")
    return offers.exists()
