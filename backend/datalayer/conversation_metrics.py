"""Keep the live and compacted contribution of a fact equivalent."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime

from django.db.models import F
from django.db.models.functions import JSONObject
from django.utils import timezone

from datalayer.models import ConversationFact, ConversationMetric


def contributions(fact):
    if fact.kind != "mensaje":
        if fact.kind in {"asignacion", "vinculo"}:
            return
        yield fact.kind, fact.detail.get("seconds")
        for topic in fact.detail.get("from_topics", []):
            yield f"resultado:{topic}:{fact.kind}", None
        return
    author = fact.detail.get("author")
    if author == "persona":
        yield "consulta", None
        for topic in fact.topics:
            yield f"tema:{topic}", None
        for topic, reply in fact.detail.get("responses", {}).items():
            yield f"respuesta:{topic}:{reply}", None
    elif author:
        yield f"mensaje:{author}", None


def duration_band(seconds):
    return "0–59 s" if seconds < 60 else "1–4 min" if seconds < 300 else "5–59 min" if seconds < 3600 else "1 h o más"


def metric_values(fact, metric):
    return (fact.occurred_at.date().replace(day=1), fact.advisor_id or 0,
            fact.channel, fact.participant, metric)


@dataclass
class MetricTotal:
    count: int = 0
    seconds: int = 0
    bands: Counter = field(default_factory=Counter)

    def add(self, seconds):
        self.count += 1
        if seconds is not None:
            self.seconds += seconds
            self.bands[duration_band(seconds)] += 1


def compact_fact(fact):
    """Move a fact's contributions into aggregates in the caller's transaction."""
    for metric, seconds in contributions(fact):
        period, advisor, channel, participant, metric = metric_values(fact, metric)
        row, _ = ConversationMetric.objects.select_for_update().get_or_create(
            period=period, advisor_key=advisor, channel=channel, participant=participant, metric=metric,
        )
        increment = MetricTotal(row.count, row.total_seconds, Counter(row.duration_bands))
        increment.add(seconds)
        ConversationMetric.objects.filter(pk=row.pk).update(
            count=increment.count, total_seconds=increment.seconds, duration_bands=dict(increment.bands),
        )


def _snapshot(advisor_id):
    facts = ConversationFact.objects.all()
    metrics = ConversationMetric.objects.all()
    if advisor_id is not None:
        facts = facts.filter(advisor_id=advisor_id)
        metrics = metrics.filter(advisor_key=advisor_id)
    detail = facts.order_by().annotate(snapshot=JSONObject(
        kind=F("kind"), occurred_at=F("occurred_at"), recorded_at=F("recorded_at"),
        advisor=F("advisor_id"), channel=F("channel"), participant=F("participant"),
        topics=F("topics"), detail=F("detail"), classified_at=F("classified_at"),
        journey=F("conversation_id"),
        expires_at=F("expires_at"), archived_at=F("archived_at"),
    )).values_list("snapshot", flat=True)
    aggregates = metrics.order_by().annotate(snapshot=JSONObject(
        period=F("period"), advisor=F("advisor_key"), channel=F("channel"),
        participant=F("participant"), metric=F("metric"), count=F("count"),
        seconds=F("total_seconds"), bands=F("duration_bands"),
    )).values_list("snapshot", flat=True)
    # Both representations come from one PostgreSQL statement and MVCC snapshot.
    return aggregates.union(detail, all=True).iterator()


def _first(existing, stamp):
    return stamp if existing is None else min(existing, stamp)


def summary(advisor_id=None):
    counts, coverage = {}, {}
    pending_since = archive_pending_since = None
    now = timezone.now()
    for row in _snapshot(advisor_id):
        if "period" in row:
            key = (date.fromisoformat(row["period"]), row["advisor"], row["channel"],
                   row["participant"], row["metric"])
            total = counts.setdefault(key, MetricTotal())
            total.count += row["count"]
            total.seconds += row["seconds"]
            total.bands.update(row["bands"])
            continue
        recorded_at = datetime.fromisoformat(row["recorded_at"])
        if row["kind"] == "mensaje" and not row["archived_at"] and datetime.fromisoformat(row["expires_at"]) > now:
            archive_pending_since = _first(archive_pending_since, recorded_at)
        if not row["classified_at"] or (row["journey"] and not row["detail"].get("journey_projected")):
            pending_since = _first(pending_since, recorded_at)
        if not row["classified_at"]:
            continue
        fact = ConversationFact(
            kind=row["kind"], occurred_at=datetime.fromisoformat(row["occurred_at"]),
            advisor_id=row["advisor"], channel=row["channel"], participant=row["participant"],
            topics=row["topics"], detail=row["detail"],
        )
        coverage[fact.kind] = _first(coverage.get(fact.kind), fact.occurred_at)
        for metric, seconds in contributions(fact):
            counts.setdefault(metric_values(fact, metric), MetricTotal()).add(seconds)
    return {
        "coverage": coverage,
        "metrics": [
            {"period": period.isoformat(), "advisor_id": advisor or None,
             "channel": channel, "participant": participant, "metric": metric,
             "count": total.count, "total_seconds": total.seconds, "duration_bands": total.bands}
            for (period, advisor, channel, participant, metric), total in sorted(counts.items())
        ],
        "pending_since": pending_since,
        "archive_pending_since": archive_pending_since,
    }
