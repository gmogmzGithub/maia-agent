"""Human review of imported listings, shared by CRM projections."""

from django.db.models import Exists, OuterRef, Q

from datalayer.models import EasyBrokerListing, EasyBrokerOfferLink


def pending_imports():
    active = EasyBrokerOfferLink.objects.filter(listing_id=OuterRef("pk"), active=True)
    return (
        EasyBrokerListing.objects.filter(status="published")
        .annotate(has_active_link=Exists(active))
        .filter(
            Q(has_active_link=False)
            | Q(links__active=True, links__offer__import_policy__review_required=True)
        )
        .distinct()
    )
