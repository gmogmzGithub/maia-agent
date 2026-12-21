"""Classify and attribute the facts of a verified conversation journey."""

import re
import unicodedata
from datetime import datetime, timedelta

from django.db import transaction
from django.db.models import OuterRef, Q, Subquery
from django.utils import timezone

from datalayer.conversation_analytics import relevant_threads
from datalayer.conversation_retention import archived_facts, expires_at
from datalayer.models import Conversation, ConversationFact, Message, WhatsAppDelivery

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


def topics_for(text):
    clean = "".join(
        char for char in unicodedata.normalize("NFD", text.casefold())
        if not unicodedata.combining(char)
    )
    return [topic for topic, pattern in TOPIC_PATTERNS.items()
            if re.search(rf"\b(?:{pattern})\b", clean)] or ["otro"]


def response_types(topics, reply_topics, question, handoff=False):
    return {
        topic: (
            ("aclaracion" if question else "directa")
            if topic in reply_topics or topic == "otro"
            else "derivacion" if handoff else "pendiente"
        )
        for topic in topics
    }


WAIT_KINDS = ("espera_respuesta", "espera_humana", "espera_asesor", "espera_sin_asignar")
SENT = {"sent", "delivered", "read"}
WAITING = {"queued", "sending", "uncertain"}


def _order(fact):
    return fact.occurred_at, fact.message_id or 0, fact.pk


def _classify(batch, now):
    keys = list(ConversationFact.objects.filter(classified_at=None).order_by(
        "recorded_at", "pk"
    ).values_list("pk", flat=True)[:batch])
    for key in keys:
        with transaction.atomic():
            fact = ConversationFact.objects.select_for_update().filter(pk=key, classified_at=None).first()
            if not fact:
                continue
            if fact.message_id and not fact.corrected:
                text = Message.objects.filter(pk=fact.message_id).values_list("text", flat=True).first()
                if text is not None:
                    fact.topics = topics_for(text)
            fact.classified_at = now
            fact.save(update_fields=["topics", "classified_at"])
    return len(keys)


def _unprojected_threads(batch):
    return ConversationFact.objects.filter(
        classified_at__isnull=False, conversation_id__isnull=False,
        detail__journey_projected__isnull=True,
    ).order_by("conversation_id").values_list("conversation_id", flat=True).distinct()[:batch]


def _delivery_candidates(batch):
    latest = WhatsAppDelivery.objects.filter(message_id=OuterRef("message_id")).order_by(
        "-created_at", "-pk"
    )
    rows = ConversationFact.objects.filter(
        kind="mensaje", classified_at__isnull=False, detail__author__in=["maia", "asesor"],
        detail__reply_projected__isnull=True, detail__reply_skipped__isnull=True,
    ).annotate(delivery_status=Subquery(latest.values("status")[:1])).filter(
        ~Q(channel="whatsapp") | (
            Q(delivery_status__isnull=False) & ~Q(delivery_status__in=WAITING)
        )
    )
    return list(rows.order_by("conversation_id").values_list(
        "conversation_id", flat=True
    ).distinct()[:batch])


def _link_outcomes(facts):
    queries = [fact for fact in facts if fact.detail.get("author") == "persona"]
    questions = {fact.message_id: fact for fact in queries}
    requests = {}
    for outcome in (fact for fact in facts if fact.kind in LINKED_OUTCOMES):
        current = outcome.detail.get("question")
        if outcome.kind in {"visita_confirmada", "visita_cancelada"}:
            request = requests.get(outcome.detail.get("appointment"))
            source = request.detail.get("question") if request else current
        else:
            query = next((fact for fact in reversed(queries) if fact.occurred_at <= outcome.occurred_at), None)
            source = query.message_id if query else current
            if outcome.kind == "visita_solicitada":
                requests[outcome.detail.get("appointment")] = outcome
        question = questions.get(source)
        if question and (current != source or outcome.detail.get("from_topics") != question.topics):
            outcome.detail.update(question=source, from_topics=question.topics)
            outcome.save(update_fields=["detail"])


def _visible_reply(fact, message, delivery):
    if fact.detail.get("reply_at"):
        return datetime.fromisoformat(fact.detail["reply_at"])
    if not message or message.is_error or message.display_kind == "hidden":
        return None
    if fact.channel != "whatsapp":
        return message.created_at
    if delivery and delivery.status in SENT:
        return delivery.sent_at
    return None


def _write_wait(reply, beginning, end, kind, advisor_id, now, expected, suffix=""):
    key = f"{kind}:{reply.message_id}:{suffix}"
    expected.add(key)
    values = {
        "kind": kind, "occurred_at": end, "expires_at": expires_at(end),
        "channel": beginning.channel, "participant": "prospecto", "advisor_id": advisor_id,
        "detail": {"seconds": int((end - beginning.occurred_at).total_seconds()),
                   "source": beginning.pk},
    }
    row, created = ConversationFact.objects.get_or_create(
        key=key, defaults={**values, "classified_at": now}
    )
    if not created and any(getattr(row, name) != value for name, value in values.items()):
        ConversationFact.objects.filter(pk=key).update(**values)


def _write_response(question, reply, clarification, handoff):
    detail = {
        "reply_topics": reply.topics,
        "reply_question": clarification,
        "reply_handoff": handoff,
        "responses": response_types(question.topics, reply.topics, clarification, handoff),
    }
    if any(question.detail.get(key) != value for key, value in detail.items()):
        question.detail.update(detail)
        question.save(update_fields=["detail"])


def _project_waits(facts, now):
    replies = [fact for fact in facts if fact.detail.get("author") in {"maia", "asesor"}]
    if not replies:
        return 0
    ids = [fact.message_id for fact in replies]
    messages = Message.objects.in_bulk(ids)
    deliveries = {
        row.message_id: row for row in WhatsAppDelivery.objects.filter(
            message_id__in=ids
        ).order_by("message_id", "-created_at", "-pk").distinct("message_id")
    }
    timeline = []
    advanced = 0
    for fact in facts:
        if fact.detail.get("author") in {"maia", "asesor"}:
            if fact.detail.get("reply_skipped"):
                continue
            delivery = deliveries.get(fact.message_id)
            end = _visible_reply(fact, messages.get(fact.message_id), delivery)
            if end is None and fact.channel == "whatsapp" and (
                delivery is None or delivery.status in WAITING
            ):
                continue
            if end is None:
                if not fact.detail.get("reply_projected"):
                    fact.detail["reply_skipped"] = True
                    fact.save(update_fields=["detail"])
                    advanced += 1
                continue
            if not fact.detail.get("reply_at"):
                fact.detail.update(reply_at=end.isoformat(), reply_projected=True)
                fact.save(update_fields=["detail"])
                advanced += 1
            timeline.append((end, 1, fact.message_id, fact))
        else:
            timeline.append((fact.occurred_at, 0, fact.message_id or 0, fact))
    timeline.sort(key=lambda item: (*item[:3], item[3].pk))

    pending, human_requests, assignments = [], [], []
    source_keys = {fact.pk for fact in facts}
    starts = {
        "espera_respuesta": [fact.occurred_at for fact in facts if fact.detail.get("author") == "persona"],
        "espera_humana": [fact.occurred_at for fact in facts if fact.kind == "solicitud_humana"],
    }
    starts["espera_sin_asignar"] = starts["espera_asesor"] = starts["espera_humana"] + [
        fact.occurred_at for fact in facts if fact.kind == "asignacion"
    ]
    for at, is_reply, _, fact in timeline:
        if not is_reply:
            if fact.detail.get("author") == "persona":
                pending.append(fact)
            elif fact.kind == "solicitud_humana":
                human_requests.append(fact)
            elif fact.kind == "asignacion":
                assignments.append(fact)
            continue
        expected = set()
        if pending:
            _write_wait(fact, pending[0], at, "espera_respuesta", pending[0].advisor_id, now, expected)
            message = messages.get(fact.message_id)
            clarification = message.text.rstrip().endswith("?") if message else False
            for question in pending:
                handoff = any(request.occurred_at >= question.occurred_at for request in human_requests)
                _write_response(question, fact, clarification, handoff)
            pending.clear()
        if fact.detail["author"] == "asesor" and human_requests:
            request = human_requests[0]
            _write_wait(fact, request, at, "espera_humana", None, now, expected)
            beginning = request
            advisor = request.detail.get("responsible")
            for change in assignments:
                if change.occurred_at >= request.occurred_at:
                    kind = "espera_asesor" if advisor else "espera_sin_asignar"
                    _write_wait(fact, beginning, change.occurred_at, kind, advisor, now, expected,
                                change.occurred_at.isoformat())
                    beginning = change
                    advisor = change.detail["responsible"]
            kind = "espera_asesor" if advisor else "espera_sin_asignar"
            _write_wait(fact, beginning, at, kind, advisor, now, expected)
            human_requests.clear()
            assignments.clear()
        _remove_superseded_waits(fact.message_id, expected, source_keys, starts)
    return advanced


def _remove_superseded_waits(message_id, expected, source_keys, starts):
    query = Q()
    for kind in WAIT_KINDS:
        query |= Q(pk__startswith=f"{kind}:{message_id}:")
    stale = ConversationFact.objects.filter(query).exclude(pk__in=expected)
    stale.filter(detail__source__in=source_keys).delete()
    # Older waits stored only the elapsed whole seconds. Replace them when
    # their starting event still exists, and preserve waits with compacted sources.
    legacy = stale.filter(detail__source__isnull=True)
    replaceable = []
    for wait in legacy:
        stamp = wait.occurred_at - timedelta(seconds=wait.detail["seconds"])
        lower = stamp - timedelta(seconds=1)
        if any(lower < start <= stamp for start in starts[wait.kind]):
            replaceable.append(wait.pk)
    legacy.filter(pk__in=replaceable).delete()


def _journey(conversation_id):
    conversation = Conversation.objects.filter(pk=conversation_id).first()
    return relevant_threads(conversation) if conversation else [conversation_id]


def _locked_journey(thread_ids):
    return ConversationFact.objects.select_for_update().filter(
        conversation_id__in=thread_ids, classified_at__isnull=False
    ).order_by("pk")


def project_pending(batch=500):
    now = timezone.now()
    processed = _classify(batch, now)
    touched = set(_unprojected_threads(batch))
    touched.update(_delivery_candidates(batch))
    done = set()
    for conversation_id in sorted(filter(None, touched)):
        if conversation_id in done:
            continue
        thread_ids = _journey(conversation_id)
        done.update(thread_ids)
        with transaction.atomic():
            facts = sorted(_locked_journey(thread_ids), key=_order)
            _link_outcomes(facts)
            processed += _project_waits(facts, now)
            for fact in facts:
                if not fact.detail.get("journey_projected"):
                    fact.detail["journey_projected"] = True
                    fact.save(update_fields=["detail"])
                    processed += 1
    return processed


@transaction.atomic
def correct_topics(message_id, topics):
    if not topics or set(topics) - set(TOPICS):
        raise ValueError("Selecciona al menos un tema del catálogo.")
    initial = archived_facts().filter(message_id=message_id).first()
    if not initial:
        return None
    now = timezone.now()
    thread_ids = _journey(initial.conversation_id)
    facts = sorted(ConversationFact.objects.select_for_update().filter(
        conversation_id__in=thread_ids, expires_at__gt=now
    ).filter(Q(classified_at__isnull=False) | Q(pk=initial.pk)).order_by("pk"), key=_order)
    question = next((fact for fact in facts if fact.pk == initial.pk), None)
    if question is None or question.expires_at <= timezone.now():
        return None
    if question.detail.get("author") != "persona":
        raise ValueError("Selecciona una consulta para corregir sus temas.")
    question.topics = sorted(set(topics))
    if "reply_topics" in question.detail:
        question.detail["responses"] = response_types(
            question.topics, question.detail["reply_topics"], question.detail["reply_question"],
            question.detail.get("reply_handoff", False),
        )
    question.corrected = True
    question.save(update_fields=["topics", "corrected", "detail"])
    _link_outcomes(facts)
    return question.topics
