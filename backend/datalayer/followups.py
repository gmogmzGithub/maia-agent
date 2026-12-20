"""Deterministic follow-up policy, context snapshots and durable daily attempts."""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from datalayer.models import (
    Appointment,
    Conversation,
    Execution,
    FollowupAttempt,
    FollowupCycle,
    FollowupPolicy,
    Message,
    Prospect,
    ProspectEvent,
    SearchIntent,
    WhatsAppDelivery,
    WhatsAppEvent,
    WhatsAppTemplate,
)
from datalayer.prospects import is_paused
from llm_ops.executions import start_execution

LOCAL = ZoneInfo("America/Mexico_City")
DAYS = (1, 5, 7, 14, 18, 22, 26, 28)
AUTH_ERRORS = {"whatsapp_token_expired", "whatsapp_auth_failed"}
PILOT_TEMPLATES = (
    "maia_retomar_operacion",
    "maia_retomar_municipio",
    "maia_retomar_tipo_municipio",
)
FIELDS = {
    "operation",
    "kind",
    "municipality",
    "neighborhood",
    "bedrooms",
    "bathrooms",
    "parking",
    "furnished",
    "accepts_pets",
    "near_schools",
}


def policy():
    row, created = FollowupPolicy.objects.get_or_create(pk=1)
    if created:
        row.refresh_from_db()
    return row


def cycle_days(cycle):
    if cycle.pilot and "days" in cycle.pilot:
        return tuple(day for day in DAYS if day in cycle.pilot["days"])
    return DAYS


def due_date(cycle, day):
    if cycle.pilot:
        first_day = cycle.pilot.get("remaining_from_day")
        if first_day in DAYS and DAYS.index(day) >= DAYS.index(first_day):
            days = cycle_days(cycle)
            return datetime.fromisoformat(cycle.pilot["remaining_start_at"]) + timedelta(
                minutes=cycle.pilot["interval_minutes"] * (days.index(day) - days.index(first_day))
            )
        return cycle.started_at + timedelta(minutes=5 + 30 * DAYS.index(day))
    return datetime.combine(
        cycle.started_at.astimezone(LOCAL).date() + timedelta(days=day),
        policy().send_time,
        tzinfo=LOCAL,
    )


def send_window(cycle):
    if cycle.pilot:
        return timedelta(minutes=min(10, cycle.pilot.get("interval_minutes", 30)))
    return timedelta(hours=1)


def end_date(cycle):
    return due_date(cycle, cycle_days(cycle)[-1]) + send_window(cycle)


@transaction.atomic
def finish_cycle(cycle, now, reason="completed"):
    freeze_intent(cycle)
    cycle.closed_at, cycle.reason = now, reason
    cycle.save(update_fields=["closed_at", "reason"])
    if cycle.pilot:
        cycle.permission = False
        cycle.save(update_fields=["permission"])
        prospect = Prospect.objects.select_for_update().get(pk=cycle.prospect_id)
        prospect.contact_opted_out = prospect.contact_opted_out or bool(
            cycle.pilot.get("restore_opted_out", True)
        )
        prospect.save(update_fields=["contact_opted_out", "updated_at"])
        Conversation.objects.filter(pk=cycle.conversation_id).update(followup_permission=False)
        ProspectEvent.objects.create(
            prospect=prospect, description="Prueba horaria terminada; permiso temporal retirado."
        )


def mark_intent(conversation):
    if not conversation.intent_started_at:
        # The triggering customer message precedes model execution and contact capture.
        latest = conversation.messages.filter(role="user").last()
        conversation.intent_started_at = latest.created_at if latest else timezone.now()
        conversation.save(update_fields=["intent_started_at", "updated_at"])
    if conversation.prospect_id:
        cycle = ensure_cycle(conversation)
        if (
            cycle
            and not cycle.closed_at
            and cycle.intent_id
            and cycle.conversation_id == conversation.pk
        ):
            SearchIntent.objects.filter(pk=cycle.intent_id, resolved_at__isnull=True).update(
                criteria=conversation.criteria
            )


@transaction.atomic
def ensure_cycle(conversation, *, new=False, actor=None):
    if conversation.phone_verification_simulated:
        return None
    if not conversation.prospect_id:
        return None
    if not conversation.intent_started_at:
        if not new:
            return None
        latest_message = conversation.messages.filter(role="user").last()
        if not latest_message:
            raise ValidationError(
                {"followup": "Primero debe existir una interacción del prospecto."}
            )
        conversation.intent_started_at = latest_message.created_at
        conversation.save(update_fields=["intent_started_at", "updated_at"])
    prospect = Prospect.objects.select_for_update().get(pk=conversation.prospect_id)
    latest = prospect.followup_cycles.order_by("-created_at", "-pk").first()
    if latest and not new:
        return latest
    now = timezone.now()
    if new:
        if latest and not latest.closed_at and now <= end_date(latest):
            raise ValidationError({"followup": "El ciclo anterior todavía no termina."})
        boundary = latest.closed_at or end_date(latest) if latest else conversation.created_at
        interaction = conversation.messages.filter(role="user", created_at__gt=boundary).last()
        if not interaction:
            raise ValidationError(
                {"followup": "Primero debe existir una nueva interacción del prospecto."}
            )
        if latest and not latest.closed_at:
            finish_cycle(latest, now)
            if latest.pilot:
                prospect.refresh_from_db(fields=["contact_opted_out"])
                conversation.refresh_from_db(fields=["followup_permission"])
        started = interaction.created_at
    else:
        started = conversation.intent_started_at
    intent = SearchIntent.objects.create(
        prospect=prospect,
        conversation=conversation,
        started_at=started,
        criteria=prospect.criteria
        if prospect.criteria_source_id in {None, conversation.pk}
        else conversation.criteria,
    )
    cycle = FollowupCycle.objects.create(
        prospect=prospect,
        conversation=conversation,
        intent=intent,
        started_at=started,
        permission=conversation.followup_permission is True and not prospect.contact_opted_out,
    )
    ProspectEvent.objects.create(
        prospect=prospect, actor=actor, description="Nuevo ciclo de seguimiento de 28 días."
    )
    return cycle


@transaction.atomic
def set_permission(conversation, allowed, *, actor=None):
    conversation = Conversation.objects.select_for_update().get(pk=conversation.pk)
    conversation.followup_permission = allowed
    conversation.save(update_fields=["followup_permission", "updated_at"])
    if not conversation.prospect_id:
        return
    prospect = Prospect.objects.select_for_update().get(pk=conversation.prospect_id)
    cycle = ensure_cycle(conversation)
    # A browser cannot overwrite another conversation's consent or history.
    owns_cycle = cycle and cycle.conversation_id == conversation.pk
    if actor is not None or conversation.channel == "whatsapp" or owns_cycle:
        prospect.contact_opted_out = not allowed
        prospect.save(update_fields=["contact_opted_out", "updated_at"])
        if not allowed:
            for active in prospect.followup_cycles.filter(closed_at__isnull=True):
                freeze_intent(active)
            prospect.followup_cycles.filter(closed_at__isnull=True).update(
                permission=False, closed_at=timezone.now(), reason="opted_out"
            )
        elif cycle and not cycle.closed_at:
            cycle.permission = True
            cycle.save(update_fields=["permission"])
        ProspectEvent.objects.create(
            prospect=prospect,
            actor=actor,
            description="Permiso de seguimiento por WhatsApp: "
            + ("aceptado." if allowed else "rechazado."),
        )


def eligible(cycle, now):
    prospect, conversation = cycle.prospect, cycle.conversation
    if conversation.phone_verification_simulated:
        return "simulated_phone"
    if (
        cycle.intent_id
        and SearchIntent.objects.filter(pk=cycle.intent_id, resolved_at__isnull=False).exists()
    ):
        return "search_resolved"
    if cycle.closed_at:
        return "closed"
    if cycle.pilot and (
        cycle.pilot.get("version") != 1 or cycle.pilot.get("recipient") != prospect.phone
    ):
        return "pilot_recipient_changed"
    if prospect.contact_opted_out or prospect.status == "not_interested":
        freeze_intent(cycle)
        reason = "opted_out" if prospect.contact_opted_out else "not_interested"
        if cycle.pilot:
            finish_cycle(cycle, now, reason)
        else:
            cycle.closed_at, cycle.reason = now, reason
            cycle.save(update_fields=["closed_at", "reason"])
        return cycle.reason
    appointments = Appointment.objects.filter(
        prospect=prospect, status__in=["pending", "confirmed", "review"]
    )
    if cycle.pilot:
        # Preserve historical test visits; any current/new visit still suspends the pilot.
        appointments = appointments.filter(end__gt=cycle.started_at)
    if appointments.exists() or (not cycle.pilot and prospect.status == "scheduled"):
        cycle.suspended, cycle.reason = True, "appointment"
        cycle.save(update_fields=["suspended", "reason"])
    if cycle.suspended:
        return cycle.reason or "suspended"
    if is_paused(conversation):
        return "paused"
    if not cycle.permission:
        return "permission_required"
    if WhatsAppEvent.objects.filter(
        status="queued", payload__kind="messages", payload__data__from=prospect.phone.lstrip("+")
    ).exists():
        return "incoming_pending"
    silence = (
        timedelta(minutes=cycle.pilot.get("silence_minutes", 5))
        if cycle.pilot
        else timedelta(hours=24)
    )
    if Message.objects.filter(
        conversation__prospect=prospect, role="user", created_at__gt=now - silence
    ).exists():
        return "recent_activity"
    return ""


def criteria_for(cycle):
    if not cycle.intent_id:
        return cycle.prospect.criteria
    intent = SearchIntent.objects.get(pk=cycle.intent_id)
    latest = cycle.prospect.followup_cycles.order_by("-created_at", "-pk").first()
    if (
        not intent.resolved_at
        and not cycle.closed_at
        and latest
        and latest.pk == cycle.pk
        and cycle.prospect.criteria_source_id
        in {
            None,
            cycle.conversation_id,
        }
    ):
        return cycle.prospect.criteria
    return intent.criteria


def freeze_intent(cycle):
    if cycle.intent_id:
        SearchIntent.objects.filter(pk=cycle.intent_id, resolved_at__isnull=True).update(
            criteria=criteria_for(cycle)
        )


def snapshot(cycle):
    prospect = cycle.prospect
    state = {
        "criteria": criteria_for(cycle),
        "intent": str(cycle.intent_id) if cycle.intent_id else None,
        "resolved": SearchIntent.objects.filter(
            pk=cycle.intent_id, resolved_at__isnull=False
        ).exists()
        if cycle.intent_id
        else False,
        "status": prospect.status,
        "paused": prospect.automation_paused,
        "opted_out": prospect.contact_opted_out,
        "next_step": prospect.next_step,
        "pilot": cycle.pilot,
        "conversations": list(
            prospect.conversations.filter(
                Q(pk=cycle.conversation_id) | Q(context_origin_id=cycle.conversation_id)
            )
            .order_by("pk")
            .values_list("pk", "revision", "automation_paused")
        ),
        "appointments": list(
            prospect.appointments.order_by("pk").values_list("pk", "status", "start", "end")
        ),
    }
    return hashlib.sha256(json.dumps(state, sort_keys=True, default=str).encode()).hexdigest()


def template_options(cycle, day=None):
    if (
        cycle.intent_id
        and SearchIntent.objects.filter(pk=cycle.intent_id, resolved_at__isnull=False).exists()
    ):
        return []
    criteria = criteria_for(cycle)
    mapping = {
        "rent": "rentar",
        "sale": "comprar",
        "house": "casa",
        "apartment": "departamento",
        "land": "terreno",
    }
    options = []
    import re

    templates = WhatsAppTemplate.objects.filter(status="APPROVED").exclude(name__in=[
        settings.WHATSAPP_OWNER_APPROVAL_TEMPLATE, settings.WHATSAPP_OWNER_PUBLISHED_TEMPLATE, settings.WHATSAPP_OWNER_UPDATE_TEMPLATE,
    ])
    if cycle.pilot:
        names = PILOT_TEMPLATES
        if day is not None and DAYS.index(day) < 3:
            names = (PILOT_TEMPLATES[DAYS.index(day)],)
        templates = templates.filter(name__in=names, language="es_MX")
    else:
        templates = templates.filter(enabled=True)
    for template in templates:
        # Only simple BODY text with numeric placeholders is supported in the pilot.
        slots = re.findall(r"\{\{(.*?)\}\}", template.body)
        if slots != [str(i + 1) for i in range(len(template.fields))] or not template.fields:
            continue
        if any(
            f not in FIELDS or criteria.get(f) is None or criteria.get(f) == ""
            for f in template.fields
        ):
            continue
        values = [
            mapping.get(str(criteria[f]), str(criteria[f]))
            if not isinstance(criteria[f], bool)
            else ("sí" if criteria[f] else "no")
            for f in template.fields
        ]
        text = template.body
        for i, value in enumerate(values, 1):
            text = text.replace("{{" + str(i) + "}}", value)
        if len(text.split()) > 45 or "\u2014" in text or text.count("?") > 1:
            continue
        options.append(
            {
                "id": template.pk,
                "name": template.name,
                "language": template.language,
                "text": text,
                "values": values,
                "body": template.body,
                "fields": template.fields,
            }
        )
    return options


def _attempt_eligibility_reason(cycle, expires_at, now):
    if now >= expires_at:
        return "expired"
    return eligible(cycle, now)


def _schedule_changed(attempt):
    return due_date(attempt.cycle, attempt.day) != attempt.due_at


def attempt_block_reason(attempt):
    if _schedule_changed(attempt):
        return "schedule_changed"
    return _attempt_eligibility_reason(attempt.cycle, attempt.expires_at, timezone.now())


def _prepared_attempt_block_reason(attempt, reason):
    if reason:
        return reason
    if snapshot(attempt.cycle) != attempt.snapshot:
        return "context_changed"
    return ""


def draft_block_reason(attempt, selected):
    reason = _prepared_attempt_block_reason(attempt, attempt_block_reason(attempt))
    if reason:
        return reason
    if selected not in template_options(attempt.cycle, attempt.day):
        return "template_changed"
    return ""


def delivery_block_reason(delivery):
    attempt = FollowupAttempt.objects.select_related("cycle__prospect", "cycle__conversation").filter(
        delivery=delivery
    ).first()
    if attempt is None:
        return None
    # Eligibility can close or suspend the cycle even when the send time changed.
    reason = _attempt_eligibility_reason(attempt.cycle, attempt.expires_at, timezone.now())
    if _schedule_changed(attempt):
        return "schedule_changed"
    reason = _prepared_attempt_block_reason(attempt, reason)
    if reason:
        return reason
    template = delivery.payload.get("template", {})
    identity = template.get("name"), template.get("language", {}).get("code"), delivery.message.text
    if not any(
        (option["name"], option["language"], option["text"]) == identity
        for option in template_options(attempt.cycle, attempt.day)
    ):
        return "template_changed"
    return ""


def sync_delivery_outcome(delivery, *, suspend_for_auth=False):
    attempts = FollowupAttempt.objects.filter(delivery=delivery)
    attempts.update(status=delivery.status, reason=delivery.error_code, updated_at=timezone.now())
    if suspend_for_auth and delivery.error_code in AUTH_ERRORS:
        FollowupCycle.objects.filter(pk__in=attempts.values("cycle_id"), closed_at__isnull=True).update(
            suspended=True, reason=delivery.error_code
        )


def recover_uncertain_deliveries():
    FollowupAttempt.objects.filter(delivery__status="uncertain").update(
        status="uncertain", reason="unknown_delivery"
    )


def resume_delivery(delivery_id):
    from worker.dispatch import enqueue_followup

    attempt = FollowupAttempt.objects.filter(delivery_id=delivery_id).values_list("pk", flat=True).first()
    if attempt is None:
        return False
    enqueue_followup(attempt)
    return True


def context(cycle):
    from django.db.models import Q

    # Source plus an authenticated reply to its follow-up, never all history by phone.
    sources = Conversation.objects.filter(
        Q(pk=cycle.conversation_id)
        | Q(
            channel="whatsapp",
            context_origin_id=cycle.conversation_id,
            prospect_id=cycle.prospect_id,
        )
    )
    messages = Message.objects.filter(
        conversation__in=sources, is_error=False, created_at__gte=cycle.started_at
    ).exclude(
        whatsappdelivery__status__in=[
            "queued",
            "sending",
            "blocked",
            "failed",
            "uncertain",
            "skipped",
        ]
    )
    from datalayer.public_history import message_projection

    return {
        "criteria": criteria_for(cycle),
        "next_step": cycle.prospect.next_step,
        "history": [{"role": m.role, "text": message_projection(m)["text"]}
                    for m in messages.order_by("created_at", "pk")],
    }


@dataclass(frozen=True)
class FollowupDraft:
    data: dict
    options: list
    execution: Execution


def _locked_attempt(attempt_id):
    return (
        FollowupAttempt.objects.select_for_update()
        .select_related("cycle__conversation", "cycle__prospect")
        .get(pk=attempt_id)
    )


def _set_attempt_status(attempt, status, reason):
    attempt.status, attempt.reason = status, reason
    attempt.save(update_fields=["status", "reason", "updated_at"])


@transaction.atomic
def claim_attempt(attempt_id) -> FollowupDraft | UUID | None:
    attempt = _locked_attempt(attempt_id)
    if attempt.delivery_id:
        return attempt.delivery_id
    if attempt.status != "queued":
        return None
    reason = attempt_block_reason(attempt)
    if reason:
        _set_attempt_status(attempt, "skipped", reason)
        return None
    options = template_options(attempt.cycle, attempt.day)
    if not options:
        _set_attempt_status(attempt, "review", "no_approved_contextual_template")
        return None
    attempt.snapshot = snapshot(attempt.cycle)
    attempt.status = "preparing"
    attempt.execution = start_execution(
        conversation=attempt.cycle.conversation,
        revision=attempt.cycle.conversation.revision,
        model=settings.ANTHROPIC_MODEL,
        purpose="followup",
    )
    attempt.save()
    return FollowupDraft(context(attempt.cycle), options, attempt.execution)


def fail_generation(attempt_id):
    FollowupAttempt.objects.filter(pk=attempt_id, status="preparing").update(
        status="review", reason="invalid_or_failed_generation", updated_at=timezone.now()
    )


@transaction.atomic
def prepare_delivery(attempt_id, selected):
    attempt = _locked_attempt(attempt_id)
    if attempt.status != "preparing":
        return None
    reason = draft_block_reason(attempt, selected)
    if reason:
        _set_attempt_status(attempt, "review" if reason == "template_changed" else "skipped", reason)
        return None
    message = Message.objects.create(
        conversation=attempt.cycle.conversation, role="assistant", text=selected["text"]
    )
    delivery = WhatsAppDelivery.objects.create(
        conversation=attempt.cycle.conversation,
        message=message,
        event_key=f"followup:{attempt.cycle_id}:{attempt.day}",
        recipient=attempt.cycle.prospect.phone.lstrip("+"),
        payload={
            "type": "template",
            "template": {
                "name": selected["name"],
                "language": {"code": selected["language"]},
                "components": [{
                    "type": "body",
                    "parameters": [{"type": "text", "text": value} for value in selected["values"]],
                }],
            },
        },
    )
    attempt.delivery, attempt.status = delivery, "prepared"
    attempt.save(update_fields=["delivery", "status", "updated_at"])
    return delivery.pk


@transaction.atomic
def maintain():
    from worker.dispatch import enqueue_followup

    now = timezone.now()
    for cycle in FollowupCycle.objects.select_related("prospect", "conversation").filter(
        closed_at__isnull=True
    ):
        for day in cycle_days(cycle):
            due = due_date(cycle, day)
            if now < due:
                continue
            attempt, created = FollowupAttempt.objects.get_or_create(
                cycle=cycle,
                day=day,
                defaults={"due_at": due, "expires_at": due + send_window(cycle)},
            )
            if created or attempt.status == "queued":
                reason = _attempt_eligibility_reason(cycle, attempt.expires_at, now)
                if reason:
                    _set_attempt_status(attempt, "skipped", reason)
                else:
                    enqueue_followup(attempt.pk)
        if now >= end_date(cycle):
            finish_cycle(cycle, now)
    # Queued work is durable; crashed generation is not automatically redrafted.
    FollowupAttempt.objects.filter(
        status="preparing", updated_at__lt=now - timedelta(minutes=3)
    ).update(status="review", reason="generation_interrupted")


def output(prospect):
    cycle = prospect.followup_cycles.order_by("-created_at", "-pk").first()
    if not cycle:
        return {"cycle": None, "opted_out": prospect.contact_opted_out, "attempts": []}
    now = timezone.now()
    next_due = next(
        (due_date(cycle, d) for d in cycle_days(cycle) if due_date(cycle, d) > now), None
    )
    return {
        "cycle": {
            "id": cycle.pk,
            "conversation_id": str(cycle.conversation_id),
            "started_at": cycle.started_at.isoformat(),
            "ends_at": end_date(cycle).isoformat(),
            "pilot": bool(cycle.pilot),
            "pilot_retry_of": cycle.pilot.get("retry_of") if cycle.pilot else None,
            "pilot_interval_minutes": cycle.pilot.get("interval_minutes", 30)
            if cycle.pilot
            else None,
            "pilot_silence_minutes": cycle.pilot.get("silence_minutes", 5) if cycle.pilot else None,
            "closed_at": cycle.closed_at.isoformat() if cycle.closed_at else None,
            "suspended": cycle.suspended,
            "permission": cycle.permission,
            "reason": cycle.reason,
            "next_at": next_due.isoformat() if next_due and not cycle.closed_at else None,
        },
        "opted_out": prospect.contact_opted_out,
        "attempts": [
            {
                "id": a.pk,
                "day": a.day,
                "label": f"Prueba {DAYS.index(a.day) + 1}" if cycle.pilot else f"Día {a.day}",
                "status": a.status,
                "reason": a.reason,
                "due_at": a.due_at.isoformat(),
                "delivery_status": a.delivery.status if a.delivery_id else None,
            }
            for a in cycle.attempts.select_related("delivery").order_by("day")
        ],
    }
