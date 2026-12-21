"""Persist analytic facts without copying conversational content into the queue."""


from datalayer.conversation_retention import expires_at
from datalayer.models import Conversation, ConversationFact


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
        row.action in {"publication_published", "automatic_publication"}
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
