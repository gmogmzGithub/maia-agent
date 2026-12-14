"""Team audiences: responsible advisor, internal facts and the next human action."""

import logging

from django.conf import settings
from django.db import transaction

from datalayer.capture_catalog import KINDS
from datalayer.deliveries import DeliveryAttempt, delivery
from datalayer.models import Advisor, Conversation, Notification, Prospect

logger = logging.getLogger(__name__)


def capture_notice(capture, action, *, milestone=None):
    from datalayer.capture_work import publication_work

    advisor = capture.advisor
    publication = publication_work(capture)
    preparing = capture.publication_authorization.get("state") in {"waiting", "queued"}
    acceptance_step = (
        "Publicación automática en preparación."
        if preparing
        else publication["reason"]
        if publication and not publication["ready"]
        else "Lista para publicar. Abre el expediente y pulsa Publicar inmueble."
    )
    next_step = {
        "Exclusividad aceptada": acceptance_step,
        "Propiedad publicada": "Publicada en el catálogo. Consulta el expediente.",
        "Publicación detenida": capture.publication_authorization.get(
            "reason", "Revisa los requisitos de publicación."
        ),
        "Captación aprobada": "Información: esperamos que el propietario revise y acepte su acuerdo.",
        "Propiedad despublicada": "Revisa la comercialización antes de volver a publicar.",
        "Cambio de asesor responsable": "Revisa el expediente que ahora tienes asignado.",
        "Solicitud del propietario": "Resuelve la solicitud del propietario.",
        "Exclusividad vencida": "Revisa y renueva la exclusividad con aceptación del propietario.",
    }.get(action, "Revisar solicitud y autorizar el siguiente paso.")
    attention = action not in {"Captación aprobada", "Propiedad publicada"} and not (
        action == "Exclusividad aceptada" and preparing
    )
    return delivery(
        "telegram",
        f"capture:{capture.pk}:event:{milestone.pk}:{action}"
        if milestone
        else f"capture:{capture.pk}:{capture.revision}:{action}",
        advisor.telegram_chat_id if advisor else "",
        "Captación: " + action,
        f"{'Requiere atención' if attention else 'Información'}\nSolicitud {capture.pk}\n{capture.data.get('title') or KINDS[capture.data.get('kind', 'house')][0]}\n{next_step}\n{settings.PUBLIC_BASE_URL}/crm?capture={capture.pk}",
        capture,
        attachment={
            "kind": "team_notice",
            "audience": "team",
            "action": action,
            "event_id": milestone.pk if milestone else None,
            "capture_revision": capture.revision,
            "request_created_at": capture.pending_request.get("created_at"),
            "route": "capture_advisor",
        },
    )


def capture_event(capture, milestone):
    if capture.status == "draft":
        return
    action = {
        "submitted": "Nueva solicitud",
        "approve": "Captación aprobada",
        "accepted": "Exclusividad aceptada",
        "publication_published": "Propiedad publicada",
        "publication_unpublished": "Propiedad despublicada",
        "publication_blocked": "Publicación detenida",
        "publication_failed": "Publicación detenida",
        "expired": "Exclusividad vencida",
        "assign": "Cambio de asesor responsable",
    }.get(milestone.action)
    if milestone.action in {"change", "withdraw", "renew"} and capture.pending_request:
        action = "Solicitud del propietario"
    if milestone.action == "renew" and capture.status == "approved":
        action = "Captación aprobada"
    if action:
        capture_notice(capture, action, milestone=milestone)


REASONS = {
    "new_prospect": "Nuevo prospecto",
    "new_interest": "Nuevo interés",
    "human_request": "Solicita atención humana",
    "paused_message": "Mensaje recibido con Maia pausada",
    "appointment": "Cita y seguimiento de visita",
}


def claim_conversation(notification_id):
    with transaction.atomic():
        event = Notification.objects.select_for_update().get(pk=notification_id)
        if event.status not in {"pending", "failed", "blocked"}:
            return None
        conversation = (
            Conversation.objects.select_for_update(of=("self",))
            .select_related("advisor")
            .get(pk=event.conversation_id)
        )
        owner = (
            Prospect.objects.select_for_update(of=("self",))
            .select_related("advisor")
            .get(pk=conversation.prospect_id)
            if conversation.prospect_id
            else conversation
        )
        advisor = event.advisor if event.reason == "appointment" else owner.advisor
        if advisor is None:
            advisor = Advisor.objects.filter(is_default=True).first()
            if advisor:
                owner.advisor = advisor
                owner.save(update_fields=["advisor", "updated_at"])
        event.advisor = advisor
        if not settings.TELEGRAM_BOT_TOKEN or not advisor or not advisor.telegram_chat_id:
            event.status = "blocked"
            event.error_code = (
                "telegram_not_configured"
                if not settings.TELEGRAM_BOT_TOKEN
                else "advisor_not_configured"
            )
            event.save(update_fields=["advisor", "status", "error_code", "updated_at"])
            logger.warning(
                "telegram_delivery notification=%s status=blocked error=%s",
                event.pk,
                event.error_code,
            )
            return None
        titles = list(conversation.interests.values_list("title", flat=True))
        summary = (
            event.summary
            or conversation.messages.filter(role="user")
            .order_by("-id")
            .values_list("text", flat=True)
            .first()
            or "Sin resumen disponible."
        )
        link = f"{settings.PUBLIC_BASE_URL}/crm?conversation={conversation.pk}"
        visit = event.payload.get("_visit")
        attention = event.reason in {"human_request", "paused_message"} or bool(
            visit and visit["attention"]
        )
        heading = visit["headline"] if visit else REASONS.get(event.reason, event.reason)
        lines = [heading, "Requiere atención" if attention else "Información"]
        if visit:
            lines.extend([visit["property"], visit["when"] + ", hora de Guadalajara"])
            if visit["attention"]:
                lines.append(summary[:1000])
        else:
            lines.append(summary[:1000])
            if titles:
                lines.append("Propiedades: " + ", ".join(titles)[:1200])
        if conversation.contact_name:
            lines.append("Cliente: " + conversation.contact_name)
        if conversation.declared_phone:
            lines.append("Contacto: " + conversation.declared_phone)
            if conversation.channel != "whatsapp":
                lines.append("Celular declarado en website; identidad sin verificar.")
        lines.append("Abrir conversación en CRM: " + link)
        outgoing = {
            "chat_id": advisor.telegram_chat_id,
            "text": "\n".join(lines),
            "link_preview_options": {"is_disabled": True},
        }
        event.payload = {
            **outgoing,
            "_audience": "team",
            **({"_visit": visit} if visit else {}),
            **(
                {"_appointment_id": event.payload["_appointment_id"]}
                if event.payload.get("_appointment_id")
                else {}
            ),
        }
        DeliveryAttempt(event).start()
        return outgoing


def current_capture_notice(row):
    """Actionable team invitations must still describe the current workflow."""
    if not row.attachment.get("event_id"):
        return True  # Compatibility with explicitly prepared legacy alerts.
    capture = row.capture
    action = row.attachment.get("action")
    if action in {
        "Nueva solicitud",
        "Captación aprobada",
        "Exclusividad aceptada",
        "Solicitud del propietario",
    } and capture.revision != row.attachment.get("capture_revision"):
        return False
    if action == "Nueva solicitud":
        return capture.status == "submitted"
    if action == "Captación aprobada":
        return capture.status == "approved"
    if action == "Exclusividad aceptada":
        return capture.status == "accepted"
    if action == "Solicitud del propietario":
        return bool(capture.pending_request) and capture.pending_request.get(
            "created_at"
        ) == row.attachment.get("request_created_at")
    if action == "Exclusividad vencida":
        return capture.status == "expired"
    if action == "Propiedad publicada":
        return capture.status == "published" and bool(
            capture.property_id and capture.property.published
        )
    if action == "Propiedad despublicada":
        return not capture.property_id or not capture.property.published
    if action == "Publicación detenida":
        return capture.publication_authorization.get("state") in {
            "blocked",
            "technical_error",
            "failed",
        }
    return True
