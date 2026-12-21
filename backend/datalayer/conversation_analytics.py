"""Persist analytic facts without copying conversational content into the queue."""

import calendar
import re
import unicodedata
from collections import Counter
from datetime import UTC

from django.db.models import Min, Q
from django.utils import timezone

from datalayer.models import Conversation, ConversationFact, ConversationMetric

TOPIC_PATTERNS = {
    "disponibilidad": r"disponib\w*|sigue en (venta|renta)|sigue libre",
    "visita": r"visit\w*|agend\w*|cita|conocerla",
    "precio": r"preci\w*|cu[aá]nto|cost\w*|presupuesto",
    "ubicacion": r"ubic\w*|direcci\w*|colonia|zona|municipio",
    "caracteristicas": r"rec[aá]mara\w*|habitaci\w*|metros|baño\w*|estacionamiento",
    "captacion": r"captaci\w*|publicar|mi (casa|inmueble|departamento)|exclusividad",
    "financiamiento": r"financia\w*|hipoteca|cr[eé]dito|infonavit",
    "atencion_humana": r"asesor\w*|persona|contact\w*",
}
TOPICS = (*TOPIC_PATTERNS, "otro")
LINKED_OUTCOMES = {"ficha_abierta", "visita_solicitada", "visita_confirmada", "visita_cancelada"}


def expires_at(occurred_at):
    stamp = occurred_at.astimezone(UTC)
    year = stamp.year + 1
    return stamp.replace(year=year, day=min(stamp.day, calendar.monthrange(year, stamp.month)[1]))


def visible_since(now=None):
    stamp = (now or timezone.now()).astimezone(UTC)
    year = stamp.year - 1
    day = min(stamp.day, calendar.monthrange(year, stamp.month)[1])
    return stamp.replace(year=year, day=day)


def unexpired(query, now=None):
    cutoff = visible_since(now)
    if cutoff.month == 2 and cutoff.day == 28 and calendar.isleap(cutoff.year):
        return query.filter(created_at__gt=cutoff).exclude(
            created_at__gte=cutoff.replace(day=29, hour=0, minute=0, second=0, microsecond=0),
            created_at__lte=cutoff.replace(day=29),
        )
    return query.filter(created_at__gt=cutoff)


def register_fact(
    key, kind, occurred_at, *, conversation=None, advisor_id=None, channel="",
    participant="", message_id=None, detail=None,
):
    if conversation:
        channel = conversation.channel
        if advisor_id is None:
            advisor_id = (
                conversation.prospect.advisor_id if conversation.prospect_id
                else conversation.advisor_id
            )
        participant = "prospecto"
    return ConversationFact.objects.get_or_create(
        key=key,
        defaults={
            "kind": kind, "occurred_at": occurred_at, "expires_at": expires_at(occurred_at),
            "conversation_id": conversation.pk if conversation else None,
            "advisor_id": advisor_id, "channel": channel, "participant": participant,
            "message_id": message_id, "detail": detail or {},
        },
    )[0]


def register_message(message, *, historical=False):
    fact = register_fact(
        f"mensaje:{message.pk}", "mensaje", message.created_at,
        conversation=message.conversation, message_id=message.pk,
        detail={"author": "asesor" if message.kind == "advisor_reply" else
                "persona" if message.role == "user" else "maia",
                "historical": historical},
    )
    if historical and fact.detail.get("historical") and fact.advisor_id:
        fact.advisor_id = None
        fact.save(update_fields=["advisor_id"])
    return fact


def topics_for(text):
    clean = "".join(
        char for char in unicodedata.normalize("NFD", text.casefold())
        if not unicodedata.combining(char)
    )
    return [topic for topic, pattern in TOPIC_PATTERNS.items()
            if re.search(rf"\b(?:{pattern})\b", clean)] or ["otro"]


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


def summary(advisor_id=None):
    counts = {}
    facts = ConversationFact.objects.filter(classified_at__isnull=False)
    metrics = ConversationMetric.objects.all()
    if advisor_id is not None:
        facts = facts.filter(advisor_id=advisor_id)
        metrics = metrics.filter(advisor_key=advisor_id)
    for row in metrics:
        key = (row.period, row.advisor_key, row.channel, row.participant, row.metric)
        counts[key] = [row.count, row.total_seconds, Counter(row.duration_bands)]
    for fact in facts.iterator():
        for metric, seconds in contributions(fact):
            count = counts.setdefault(metric_values(fact, metric), [0, 0, Counter()])
            count[0] += 1
            if seconds is not None:
                count[1] += seconds
                count[2][duration_band(seconds)] += 1
    pending = ConversationFact.objects.all()
    if advisor_id is not None:
        pending = pending.filter(advisor_id=advisor_id)
    coverage = {
        row["kind"]: row["first"]
        for row in facts.values("kind").annotate(first=Min("occurred_at"))
    }
    return {
        "coverage": coverage,
        "metrics": [
            {"period": period.isoformat(), "advisor_id": advisor or None,
             "channel": channel, "participant": participant, "metric": metric,
             "count": values[0], "total_seconds": values[1], "duration_bands": values[2]}
            for (period, advisor, channel, participant, metric), values in sorted(counts.items())
        ],
        "pending_since": pending.filter(classified_at__isnull=True).order_by("recorded_at")
        .values_list("recorded_at", flat=True).first(),
        "archive_pending_since": pending.filter(
            Q(kind="mensaje", archived_at__isnull=True), expires_at__gt=timezone.now()
        ).order_by("recorded_at").values_list("recorded_at", flat=True).first(),
    }


def actor_advisor(actor):
    from datalayer.models import Advisor

    if actor:
        return Advisor.objects.filter(user_id=actor.pk).values_list("pk", flat=True).first()
    return None


def capture_fact(row):
    kind = {
        "submitted": "captacion_enviada", "accepted": "exclusividad_aceptada",
        "change": "cambio_solicitado", "update": "correccion_aplicada",
    }.get(row.action)
    if kind:
        register_fact(
            f"captacion:{row.pk}", kind, row.created_at, channel="website",
            participant="equipo" if row.action == "update" else "propietario",
            advisor_id=actor_advisor(row.actor) if row.action == "update" else row.capture.advisor_id,
        )


def property_fact(row):
    if (
        row.action in {"publish", "publication_published", "automatic_publication"}
        or row.action == "source_publication" and row.reason == "publicar"
    ):
        register_fact(
            f"propiedad:{row.pk}", "publicacion", row.created_at,
            participant="equipo", advisor_id=actor_advisor(row.actor),
        )


def closing_fact(row):
    if row.status == "confirmed" and row.action in {"confirm", "complete"}:
        register_fact(
            f"cierre:{row.pk}", "cierre", row.created_at,
            participant="equipo", advisor_id=actor_advisor(row.actor),
        )


def appointment_fact(row, kind):
    appointment = row.appointment
    return register_fact(
        f"cita:{row.pk}:{kind}", kind,
        row.created_at if kind == "visita_solicitada" else row.updated_at,
        conversation=appointment.conversation, advisor_id=actor_advisor(row.actor),
        detail={"appointment": str(appointment.pk)},
    )


def record_assignment(event, conversation, advisor_id, *, taken=False):
    fact = register_fact(
        f"asignacion:{event.pk}:{conversation.pk}", "asignacion", event.created_at,
        conversation=conversation, detail={"responsible": advisor_id},
    )
    if taken:
        register_fact(
            f"atencion:{event.pk}:{conversation.pk}", "caso_tomado", event.created_at,
            conversation=conversation, advisor_id=actor_advisor(event.actor),
        )
    return fact


def human_request(conversation):
    if conversation.human_requested_at:
        stamp = conversation.human_requested_at
        responsible = None
        if conversation.prospect_id and conversation.prospect.status == "attending":
            responsible = conversation.prospect.advisor_id
        register_fact(
            f"humano:{conversation.pk}:{stamp.isoformat()}", "solicitud_humana", stamp,
            conversation=conversation, detail={"responsible": responsible},
        )


def relevant_threads(conversation):
    # context_origin is written by the verified follow-up continuation.
    anchor = conversation.context_origin_id or conversation.pk
    return [anchor, *Conversation.objects.filter(
        context_origin_id=anchor
    ).values_list("pk", flat=True)]



def response_types(topics, reply_topics, question, handoff=False):
    return {
        topic: (
            ("aclaracion" if question else "directa")
            if topic in reply_topics or topic == "otro"
            else "derivacion" if handoff else "pendiente"
        )
        for topic in topics
    }
