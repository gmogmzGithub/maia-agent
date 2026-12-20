"""A task is a current domain predicate, never a notification read receipt."""

from dataclasses import dataclass
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.db.models import Max, Q
from django.utils import timezone

from datalayer.access import Access, administrator, scope
from datalayer.models import (
    Advisor,
    Appointment,
    CalendarAuthorization,
    Capture,
    Closing,
    Conversation,
    EasyBrokerConnection,
    Notification,
    WhatsAppDelivery,
    WhatsAppEvent,
)


@dataclass(frozen=True)
class WorkItem:
    payload: dict
    attention: dict[str, int | str | None]


def pending_work(actor, session_hash=None):
    return [item.payload for item in work_items(actor, session_hash)]


def work_items(actor, session_hash=None):
    from datalayer.capture_work import capture_work
    from datalayer.captures import with_capture_work

    now = timezone.now()
    items = {}

    def add(
        identity, action, title, responsible, since, href, group, reason, *,
        attention=None, **metadata,
    ):
        key = f"{identity}:{action}"
        payload = {
            "id": key,
            "action": action,
            "title": title,
            "responsible": responsible or "Administrador: asignar responsable",
            "since": since.isoformat() if hasattr(since, "isoformat") else since,
            "href": href,
            "priority": group,
            "reason": reason,
            "record_id": str(identity),
            **metadata,
        }
        destinations = attention or {}
        if metadata.get("prospect_id"):
            destinations["prospect_ids"] = metadata["prospect_id"]
        items[key] = WorkItem(payload, destinations)

    captures = with_capture_work(scope(Capture.objects.exclude(status="draft"), actor, "capture"))
    for row in captures:
        title = row.data.get("title") or "Solicitud de captación"
        who = row.advisor.name if row.advisor else ""
        href = f"/crm?capture={row.pk}"
        for action in capture_work(row)["actions"]:
            destinations = {"captures": str(row.pk)}
            if action["action"] == "publish" and action.get("ready"):
                destinations["inventory"] = action["property_id"]
            add(
                row.pk,
                action["action"],
                title,
                who,
                action["since"],
                href,
                action["priority"],
                action["reason"],
                attention=destinations,
                **{
                    key: value
                    for key, value in action.items()
                    if key not in {"action", "since", "priority", "reason"}
                },
            )
        if (
            administrator(actor)
            and row.status in {"submitted", "approved", "accepted", "published"}
            and (not row.advisor or not row.advisor.telegram_chat_id)
        ):
            add(
                row.pk,
                "assignment",
                title,
                "Administrador",
                row.submitted_at or row.created_at,
                "/crm?section=advisors",
                0,
                "Asignar asesor" if not row.advisor else "Vincular Telegram del asesor",
            )
    from datalayer.visit_followup import next_workday, pending_visits

    assigned_prospects = set()
    for row in scope(
        Conversation.objects.filter(human_requested=True)
        .annotate(requested_at=Max("notifications__created_at", filter=Q(notifications__reason="human_request")))
        .select_related("prospect__advisor", "advisor")
        .order_by("updated_at", "pk"),
        actor,
        "conversation",
    ):
        if row.prospect_id is not None:
            if row.prospect_id in assigned_prospects:
                continue
            assigned_prospects.add(row.prospect_id)
        advisor = row.prospect.advisor if row.prospect_id else row.advisor
        since = row.human_requested_at or row.requested_at or row.updated_at
        add(
            row.pk,
            "attend",
            row.prospect.name or row.prospect.phone if row.prospect_id else "Solicitud de atención",
            advisor.name if advisor else "",
            since,
            f"/crm?prospect={row.prospect_id}"
            if row.prospect_id
            else f"/crm?conversation={row.pk}",
            0,
            "Solicitud humana sin respuesta tras un día hábil" if now >= next_workday(since) else "Atender solicitud humana",
            attention={"prospects": str(row.pk)},
            prospect_id=row.prospect_id,
        )
    for row, responsible, reason in pending_visits(actor, now):
        add(f"{row.message_id}:{row.property_id}", "unconfirmed_visit", row.property.title, responsible, row.due_at,
            f"/crm?conversation={row.conversation_id}", 0, reason,
            attention={"prospects": str(row.conversation_id)}, prospect_id=row.conversation.prospect_id,
            conversation_id=str(row.conversation_id), visit_offer_message=row.message_id, property_id=row.property_id)
    visits = scope(
        Appointment.objects.select_related("property", "advisor").filter(
            status__in=["review", "confirmed"]
        ),
        actor,
        "appointment",
    )
    for row in visits:
        destinations = {"appointments": str(row.pk)}
        if row.status == "review":
            action, reason, group = "review_visit", "Resolver cita por revisar", 0
        elif row.end <= now:
            action, reason, group = "visit_result", "Registrar resultado de la cita", 0
        elif row.start <= now + timedelta(days=1):
            action, reason, group = "visit", "Próxima cita", 1
            destinations = {}
        else:
            continue
        add(
            row.pk,
            action,
            row.property.title,
            row.advisor.name if row.advisor else "",
            row.start if group == 1 else row.updated_at,
            f"/crm?appointment={row.pk}",
            group,
            reason,
            attention=destinations,
        )
    # A visit advisor can resolve their delivery without gaining conversation access.
    from datalayer.deliveries import can_retry

    access = Access(actor)
    conversations = access.scope(Conversation.objects.all(), "conversation")
    conversation_ids = set(conversations.values_list("pk", flat=True))
    appointment_ids = [
        str(pk)
        for pk in scope(Appointment.objects.all(), actor, "appointment").values_list(
            "pk", flat=True
        )
    ]
    for row in (
        Notification.objects.filter(
            status__in=["failed", "blocked", "uncertain"],
        )
        .filter(
            Q(conversation__in=conversations)
            | Q(reason="appointment", **{"payload___appointment_id__in": appointment_ids})
        )
        .select_related("conversation__prospect__advisor", "conversation__advisor", "advisor")
    ):
        # Validate that a stored appointment identifier actually belongs to this conversation.
        try:
            access.require_notification(row)
        except PermissionDenied:
            continue
        responsible = (
            row.advisor
            if row.reason == "appointment"
            else row.conversation.prospect.advisor
            if row.conversation.prospect_id
            else row.conversation.advisor
        )
        appointment_id = row.payload.get("_appointment_id") if row.reason == "appointment" else None
        conversation_id = str(row.conversation_id) if row.conversation_id in conversation_ids else None
        add(
            f"team-notice:{row.pk}",
            "team_notification",
            "Aviso al equipo requiere revisión",
            responsible.name if responsible else "",
            row.created_at,
            f"/crm?appointment={appointment_id}"
            if appointment_id
            else f"/crm?conversation={row.conversation_id}",
            0,
            f"Telegram: {row.status}. "
            + (
                "Revisar antes de reenviar"
                if row.status == "uncertain"
                else "Revisar destinatario y entrega"
            ),
            attention={"appointments": appointment_id}
            if appointment_id
            else {"prospects": conversation_id},
            prospect_id=row.conversation.prospect_id
            if row.conversation_id in conversation_ids
            else None,
            conversation_id=conversation_id,
            appointment_id=appointment_id,
            notification_id=row.pk,
            can_retry=can_retry(row),
        )
    for row in WhatsAppDelivery.objects.filter(
        status__in=["blocked", "failed", "uncertain"],
        conversation__in=scope(Conversation.objects.all(), actor, "conversation"),
    ).select_related("conversation__prospect__advisor", "conversation__advisor"):
        conversation = row.conversation
        advisor = conversation.prospect.advisor if conversation.prospect_id else conversation.advisor
        href = f"/crm?conversation={row.conversation_id}"
        if row.message_id:
            href += f"&message={row.message_id}"
        add(
            row.pk,
            "whatsapp",
            "Entrega de WhatsApp requiere revisión",
            advisor.name if advisor else "",
            row.created_at,
            href,
            0,
            row.error_code or row.status,
            attention={"prospects": str(row.conversation_id)},
            prospect_id=conversation.prospect_id,
            conversation_id=str(row.conversation_id),
            delivery_id=str(row.pk),
            message_id=row.message_id,
        )
    for row in scope(
        Closing.objects.filter(status="draft").select_related("offer__advisor"), actor, "closing"
    ):
        add(
            row.pk,
            "confirm_closing",
            row.offer.title if row.offer_id else "Cierre histórico",
            row.offer.advisor.name if row.offer_id and row.offer.advisor else "Administrador",
            row.created_at,
            f"/crm?closing={row.pk}&resume=1",
            2,
            "Revisar y confirmar el borrador de cierre",
        )
    if administrator(actor):
        from datalayer.easybroker.work import pending_imports

        for row in pending_imports():
            add(
                row.pk,
                "review_import",
                row.public_id,
                "Administrador",
                row.updated_at,
                "/crm?section=easybroker",
                0,
                "Revisar ficha importada de EasyBroker",
                attention={"easybroker": str(row.pk)},
            )
        for row in EasyBrokerConnection.objects.filter(enabled=True).exclude(error_code=""):
            add(
                row.pk,
                "connection",
                row.name,
                "Administrador",
                row.last_success_at or row.created_at,
                "/crm?section=easybroker",
                0,
                "Resolver conexión de EasyBroker: " + row.error_code,
                attention={"connection_warnings": str(row.pk)},
            )
        if WhatsAppEvent.objects.filter(status="review").exists():
            add(
                "whatsapp",
                "incoming_review",
                "Mensajes entrantes por revisar",
                "Administrador",
                WhatsAppEvent.objects.filter(status="review").earliest("received_at").received_at,
                "/crm?section=prospects",
                0,
                "Resolver mensajes de WhatsApp que no pudieron procesarse",
            )
    if administrator(actor) and not Advisor.objects.filter(is_default=True).exists():
        add(
            "team",
            "default_advisor",
            "Asignación inicial",
            "Administrador",
            None,
            "/crm?section=advisors",
            0,
            "Seleccionar asesor predeterminado",
        )
    if session_hash is not None:
        for row in (
            CalendarAuthorization.objects.filter(
                actor=actor,
                session_hash=session_hash,
                consumed=False,
                created_at__gt=now - timedelta(minutes=10),
            )
            .exclude(candidate="")
            .select_related("advisor")
        ):
            add(
                row.advisor_id,
                "calendar_confirm",
                "Confirma tu calendario",
                row.advisor.name,
                row.created_at,
                f"/crm?calendar_advisor={row.advisor_id}",
                0,
                "Confirmar la cuenta de Google autorizada",
                attention={"advisors": row.advisor_id},
            )
    return sorted(
        items.values(),
        key=lambda item: (
            item.payload["priority"], item.payload["since"] or now.isoformat(), item.payload["id"]
        ),
    )
