"""Notification policy: a domain change selects audiences, each audience selects content.

Owner notices and team alerts share durable delivery mechanics, never private text.
Authentication and commercial followups retain their own eligibility policies.
"""

from django.db import transaction
from django.utils import timezone

from datalayer.models import Notification, Prospect


@transaction.atomic
def capture_event(capture, milestone):
    from datalayer import owner_notices, team_notices

    owner_notices.capture_event(capture, milestone)
    team_notices.capture_event(capture, milestone)


@transaction.atomic
def team_notice(
    conversation, reason, key, summary="", *, advisor_id=None, payload=None, return_created=False
):
    from worker.dispatch import enqueue_notification

    row, created = Notification.objects.get_or_create(
        event_key=key,
        defaults={
            "conversation": conversation,
            "advisor_id": advisor_id,
            "reason": reason,
            "summary": summary[:1000],
            "payload": {**(payload or {}), "_audience": "team"},
        },
    )
    if created:
        enqueue_notification(row.pk)
    return (row, created) if return_created else row


@transaction.atomic
def conversation_notice(conversation, reason, key, summary=""):
    advisor_id = conversation.advisor_id
    if conversation.prospect_id:
        advisor_id = Prospect.objects.get(pk=conversation.prospect_id).advisor_id
    notification, created = team_notice(
        conversation, reason, key, summary, advisor_id=advisor_id, return_created=True
    )
    if created and conversation.prospect_id:
        Prospect.objects.filter(pk=conversation.prospect_id).update(updated_at=timezone.now())
    return notification


@transaction.atomic
def appointment_result(appointment, key, summary, *, headline=None, notify_client=True):
    from datalayer.appointments import visit_time
    from datalayer.public_history import public_title

    if notify_client and appointment.conversation.channel == "whatsapp":
        from datalayer.whatsapp import reply

        if not appointment.conversation.whatsapp_deliveries.filter(
            event_key=f"visit-result:{key}"
        ).exists():
            when = visit_time(appointment.start, appointment.end)
            if appointment.status == "cancelled":
                public_summary = f"Listo, tu visita a {public_title(appointment.property)} quedó cancelada. Cuando quieras retomarla, escríbeme."
            elif appointment.status == "confirmed":
                public_summary = f"Tu visita a {public_title(appointment.property)} ya quedó agendada para el {when}, hora de Guadalajara. Te recibirá {appointment.advisor.name}."
            else:
                public_summary = "Todavía no pude completar el cambio de tu visita. Dejé la solicitud para que tu asesor la revise."
            reply(appointment.conversation, public_summary, f"visit-result:{key}")

    if notify_client:
        from datalayer.owner_notices import appointment_update

        appointment_update(appointment, key, headline=headline)
    recipients = {appointment.advisor_id, appointment.prospect.advisor_id} - {None}
    for advisor_id in recipients:
        team_notice(
            appointment.conversation,
            "appointment",
            f"visit:{key}:{advisor_id}",
            summary,
            advisor_id=advisor_id,
            payload={
                "_appointment_id": str(appointment.pk),
                "_visit": {
                    "headline": headline or "Visita requiere atención",
                    "property": appointment.property.title,
                    "when": visit_time(appointment.start, appointment.end),
                    "attention": headline is None,
                },
            },
        )
