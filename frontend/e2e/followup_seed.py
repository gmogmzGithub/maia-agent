"""Attach a synthetic, previously verified prospect to a browser-owned conversation."""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from datalayer.followups import LOCAL, policy
from datalayer.models import Advisor, Conversation, Message, Prospect, WhatsAppTemplate


@transaction.atomic
def prepare(conversation_id, opt_out_first):
    if settings.DATABASES["default"]["NAME"] != "maia_e2e":
        raise RuntimeError("The follow-up seed belongs to the isolated lab")
    now = timezone.now()
    due = (now.astimezone(LOCAL) - timedelta(minutes=2)).replace(second=0, microsecond=0)
    send_policy = policy()
    send_policy.send_time = due.time()
    send_policy.save(update_fields=["send_time"])
    started = due - timedelta(days=5)
    criteria = {"kind": "house", "municipality": "Zapopan", "operation": "rent"}
    advisor, _ = Advisor.objects.get_or_create(name="Asesor sintético B1")
    prospect = Prospect.objects.create(
        phone="+523312345695" if opt_out_first else "+523312345696",
        name="Prospecto B1 baja primero" if opt_out_first else "Prospecto B1 aceptación primero",
        advisor=advisor,
        criteria=criteria,
    )
    conversation = Conversation.objects.get(pk=conversation_id)
    conversation.prospect = prospect
    conversation.declared_phone = prospect.phone
    conversation.verified_phone = prospect.phone
    conversation.contact_name = prospect.name
    conversation.phone_verified_at = started
    conversation.intent_started_at = started
    conversation.criteria = criteria
    conversation.save()
    message = Message.objects.create(
        conversation=conversation,
        role="user",
        text="Preparar y pausar B1, busco casa en Zapopan." if opt_out_first else "Busco casa en Zapopan.",
    )
    Message.objects.filter(pk=message.pk).update(created_at=started)
    WhatsAppTemplate.objects.get_or_create(
        name="retomar_busqueda_e2e",
        language="es_MX",
        defaults={
            "body": "¿Retomamos tu búsqueda de {{1}} en {{2}}?",
            "fields": ["kind", "municipality"],
            "status": "APPROVED",
            "enabled": True,
            "synced_at": now,
        },
    )
    return prospect.pk
