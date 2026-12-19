"""Owner milestones: durable per-channel notices, without accepting an agreement."""

import hashlib
import json
from datetime import datetime

from django.conf import settings
from django.db import transaction

from datalayer.capture_approval import active_agreement, approval_matches
from datalayer.deliveries import delivery
from datalayer.models import CaptureDelivery
from datalayer.phone_verification import owner_verified, simulated


def approval_whatsapp(capture, snapshot):

    milestone = (
        capture.events.filter(action__in=["approve", "renew"])
        .order_by("-pk")
        .values_list("pk", flat=True)
        .first()
    )
    identity = hashlib.sha256(
        json.dumps([milestone, snapshot["data"], snapshot["reviewed_at"]], sort_keys=True).encode()
    ).hexdigest()[:32]
    metadata = {
        "kind": "owner_notice",
        "notice": "approval",
        "approval": snapshot,
        "approval_event": milestone,
        "simulated": simulated(),
        "title": snapshot["title"],
        "button_value": str(capture.pk),
    }
    row = delivery(
        "whatsapp",
        f"capture:{capture.pk}:approval:{identity}:whatsapp",
        capture.owner.phone,
        "Revisa el acuerdo de tu propiedad",
        f"Tu propiedad {snapshot['title']} fue aprobada. Revisa y acepta el acuerdo de exclusividad para que el equipo pueda publicarla.\n{snapshot['review_url']}",
        capture,
        attachment=metadata,
    )
    capture.deliveries.filter(
        channel="whatsapp", attachment__notice="approval", status="pending"
    ).exclude(pk=row.pk).update(status="superseded", error_code="new_approval")
    return row


def published(capture, *, milestone=None):

    agreement = active_agreement(capture)
    if not agreement:
        return
    milestone = milestone or capture.events.filter(action="publication_published").order_by("-pk").values_list("pk", flat=True).first()
    title = str(capture.data.get("title") or "Tu propiedad")
    url = f"{settings.PUBLIC_BASE_URL.rstrip('/')}/propiedades/{capture.property_id}"
    metadata = {
        "kind": "owner_notice",
        "notice": "published",
        "agreement_id": agreement.pk,
        "publication_event": milestone,
        "property_id": capture.property_id,
        "title": title,
        "review_url": url,
        "button_value": str(capture.property_id),
    }
    for channel, recipient in [("email", capture.owner.email), ("whatsapp", capture.owner.phone)]:
        delivery(
            channel,
            f"capture:{capture.pk}:publication:{milestone or agreement.pk}:published:{channel}",
            recipient,
            "Tu propiedad ya está publicada",
            f"Tu propiedad {title} ya está publicada en Maia.\nPuedes consultar la ficha aquí:\n{url}",
            capture,
            attachment={**metadata, "simulated": channel == "whatsapp" and simulated()},
        )


def current(capture, metadata):
    if not capture:
        return False
    if metadata.get("notice") == "approval":
        milestone = (
            capture.events.filter(action__in=["approve", "renew"])
            .order_by("-pk")
            .values_list("pk", flat=True)
            .first()
        )
        return milestone == metadata.get("approval_event") and approval_matches(
            capture, metadata.get("approval", {})
        )
    if metadata.get("notice") == "published":

        agreement = active_agreement(capture)
        return bool(
            agreement
            and agreement.pk == metadata.get("agreement_id")
            and capture.status == "published"
            and capture.property_id == metadata.get("property_id")
            and capture.property.published
        )
    if metadata.get("notice") == "update":
        return metadata.get("capture_id") == str(capture.pk) and bool(metadata.get("event_identity"))
    return False


def whatsapp_block(row):
    owner = row.capture.owner
    if row.recipient != owner.phone or not owner_verified(owner):
        return "owner_phone_not_verified"
    if row.attachment.get("simulated"):
        return "" if simulated() else "simulation_disabled"
    if owner.phone_verification_simulated:
        return "owner_phone_not_verified"
    return ""


def projection(capture):
    # No phone, provider IDs, approval snapshot or callback token in owner-facing output.
    rows = sorted(capture.deliveries.all(), key=lambda row: row.created_at, reverse=True)
    result, seen = [], set()
    for row in rows:
        if row.channel not in {"email", "whatsapp"}:
            continue
        kind = row.attachment.get("kind")
        if kind not in {"capture_contract", "owner_notice"}:
            continue
        notice = "approval" if kind == "capture_contract" else row.attachment.get("notice")
        key = row.channel, notice
        if key in seen:
            continue
        seen.add(key)
        result.append({"channel": row.channel, "notice": notice, "status": row.status})
    return result


def apply_whatsapp_status(item):
    from datalayer.whatsapp import canonical_number

    token = str(item.get("biz_opaque_callback_data", ""))
    rows = CaptureDelivery.objects.select_for_update().filter(channel="whatsapp", provider="meta")
    row = rows.filter(provider_id=item["id"]).first()
    if not row and token.startswith("capture:"):
        parts = token.split(":")
        if len(parts) == 3 and parts[1].isdigit():
            row = rows.filter(pk=int(parts[1]), attachment__send_token=parts[2]).first()
    if not row or row.status not in {"sending", "sent", "uncertain", "delivered", "read"}:
        return
    if token and token != f"capture:{row.pk}:{row.attachment.get('send_token')}":
        return
    if row.provider_id and row.provider_id != item["id"]:
        return
    if canonical_number(str(item.get("recipient_id", ""))) != canonical_number(
        row.recipient.lstrip("+")
    ):
        return
    status, rank = item.get("status"), {"sent": 1, "delivered": 2, "read": 3}
    if (
        rank.get(status, 0) > rank.get(row.status, 0)
        or status == "failed"
        and row.status not in {"delivered", "read"}
    ):
        row.status, row.provider_id = status, item["id"]
        row.error_code = "whatsapp_delivery_failed" if status == "failed" else ""
        row.save(update_fields=["status", "provider_id", "error_code", "updated_at"])


OWNER_CHANGES = {
    "submitted": ("Recibimos tu propiedad", "Recibimos tu solicitud. Tu asesor revisará la información y te avisaremos del siguiente paso."),
    "update": ("Actualizamos los datos de tu propiedad", "El equipo actualizó los datos de tu inmueble. La solicitud vuelve a revisión antes de solicitar un nuevo acuerdo."),
    "accepted": ("Recibimos tu aceptación de exclusividad", "Tu aceptación quedó registrada. Te avisaremos cuando la propiedad esté publicada."),
    "withdraw": ("Tu propiedad fue retirada", "Retiramos tu propiedad del catálogo y terminó la exclusividad vigente. Consulta el expediente o contacta a tu asesor."),
    "reject": ("Tu solicitud no fue aprobada", "El equipo no aprobó la solicitud. Contacta a tu asesor para conocer el siguiente paso."),
    "expired": ("Venció la exclusividad de tu propiedad", "La exclusividad venció y tu propiedad dejó de estar publicada. Una renovación requiere tu aceptación expresa."),
    "restore": ("Retomamos la revisión de tu propiedad", "Retomamos la comercialización de tu inmueble. El equipo revisará los requisitos antes de solicitar otra aceptación y publicación."),
    "resolve_request": ("Tu solicitud fue atendida", "El equipo atendió tu solicitud sobre el inmueble. Consulta el estado actualizado o contacta a tu asesor."),
    "assign": ("Cambió el asesor de tu propiedad", "Actualizamos al asesor responsable de tu inmueble. Puedes consultar sus datos de contacto en tu expediente."),
    "valuation": ("Tu opinión de valor está disponible", "Tu asesor compartió una opinión de valor. Puedes consultarla en el expediente de tu inmueble."),
    "change": ("Recibimos tu solicitud de cambio", "Registramos tu solicitud de cambio. Tu asesor la revisará y te avisaremos cuando sea atendida."),
    "renew": ("Recibimos tu solicitud de renovación", "Registramos tu solicitud de renovación. Una nueva exclusividad requiere revisión y tu aceptación expresa."),
    "closed": ("Terminó la comercialización de tu propiedad", "El equipo registró el cierre de la operación. La propiedad dejó de estar publicada y terminó la exclusividad vigente."),
    "closing_correct": ("Actualizamos el registro de cierre", "El equipo corrigió el registro de cierre de tu propiedad. Contacta a tu asesor para revisar la actualización."),
    "closing_annul": ("Se anuló el registro de cierre", "El equipo anuló el registro de cierre. Tu propiedad no se publica automáticamente; el asesor debe revisar su reapertura."),
    "closing_reverse": ("Se registró la reversión de la operación", "El equipo registró la reversión de la operación de tu inmueble. Contacta a tu asesor para conocer los siguientes pasos."),
    "closing_reopened": ("Se reabrió el expediente de tu propiedad", "El equipo reabrió el expediente. La propiedad vuelve a revisión antes de cualquier nueva publicación."),
    "publication_unpublished": ("Tu propiedad dejó de estar publicada", "La ficha de tu propiedad dejó de estar visible en el catálogo. Consulta el estado actualizado o contacta a tu asesor."),
    "publication_blocked": ("Tu publicación requiere revisión", "Todavía no publicamos tu propiedad. El equipo debe resolver un requisito; te avisaremos cuando esté publicada."),
    "publication_retrying": ("Seguimos preparando tu publicación", "La publicación todavía no se ha completado. Estamos intentando resolverlo y te avisaremos del resultado."),
    "publication_failed": ("El equipo revisará tu publicación", "No pudimos completar la publicación automática. Tu asesor debe revisarla; te avisaremos cuando esté publicada."),
}


def update(capture, identity, title, message, *, occurred_at=None):
    """Freeze owner-safe facts and timestamp; never copy internal notes or summaries."""
    from django.utils import timezone


    identity = hashlib.sha256(identity.encode()).hexdigest()
    recorded = timezone.localtime(occurred_at or timezone.now())
    when = recorded.strftime("%d/%m/%Y %H:%M") + " (hora de Ciudad de México)"
    url = f"{settings.PUBLIC_BASE_URL}/propietarios?capture={capture.pk}"
    metadata = {
        "kind": "owner_notice", "notice": "update", "capture_id": str(capture.pk),
        "event_identity": identity, "title": str(capture.data.get("title") or "Tu propiedad"),
        "public_message": message, "update_title": title,
        "occurred_at": recorded.isoformat(), "when": when,
        "review_url": url, "button_value": str(capture.pk),
    }
    rows = []
    for channel, recipient in [("email", capture.owner.email), ("whatsapp", capture.owner.phone)]:
        rows.append(delivery(channel, f"capture:{capture.pk}:update:{identity}:{channel}", recipient,
            title, f"{metadata['title']}\n\n{message}\n\nActualización registrada el {when}.\nConsulta tu expediente para ver el estado actual:\n{url}",
            capture, attachment={**metadata, "simulated": channel == "whatsapp" and simulated()}))
    return rows


def capture_event(capture, milestone):
    action = milestone.action
    if action == "publication_published":
        published(capture, milestone=milestone.pk)
        return
    if action == "approve" or action == "renew" and capture.status == "approved":
        request_acceptance(capture)
        return
    if capture.status == "draft" or action in {"publish", "automatic_publication", "retry_delivery"}:
        return  # Approval/publication already have their own notices; transport retries are not new changes.
    if action == "valuation" and not capture.valuation_communicated_at:
        return
    title, message = OWNER_CHANGES.get(action, (
        "Tu expediente de propiedad tiene una actualización",
        "Actualizamos tu expediente. Consulta el estado registrado y el siguiente paso, o contacta a tu asesor.",
    ))
    if action == "withdraw" and capture.pending_request.get("kind") == "withdraw" and capture.status not in {"withdrawn", "closed"}:
        title, message = "Recibimos tu solicitud de retirada", "Registramos tu solicitud de retirada. Tu asesor debe atenderla; te avisaremos cuando la propiedad se retire."
    update(capture, f"event:{milestone.pk}", title, message, occurred_at=milestone.created_at)


def appointment_update(appointment, key, *, headline=None):
    from datalayer.appointments import visit_time
    from datalayer.models import Capture

    capture = Capture.objects.filter(property_id=appointment.property_id).first()
    if not capture:
        return
    messages = {
        "confirmed": ("Cita confirmada en tu propiedad", "Se confirmó una visita a tu inmueble"),
        "cancelled": ("Cita cancelada en tu propiedad", "Se canceló una visita a tu inmueble"),
        "review": ("Una cita requiere revisión", "Tu asesor debe revisar una cita antes de confirmar el siguiente paso"),
        "done": ("Se realizó una visita a tu propiedad", "El equipo registró que se realizó la visita a tu inmueble"),
        "no_show": ("Una visita no se realizó", "El equipo registró que la visita a tu inmueble no se realizó"),
        "failed": ("No se pudo confirmar una cita", "No se pudo completar una solicitud de cita; tu asesor revisará el siguiente paso"),
        "pending": ("Recibimos una solicitud de visita", "Hay una solicitud de visita pendiente de confirmación"),
    }
    if appointment.status not in messages:
        return
    title, message = messages[appointment.status]
    if str(key).startswith("failed:"):
        title, message = "No se completó un cambio de cita", "No se pudo completar una solicitud de cambio de cita. Tu asesor revisará el siguiente paso"
    elif headline == "Visita reprogramada":
        title, message = "Cita reprogramada en tu propiedad", "Se reprogramó una visita a tu inmueble"
    message += f". Horario de referencia: {visit_time(appointment.start, appointment.end)}, hora de Guadalajara. Consulta a tu asesor para coordinar el acceso."
    update(capture, f"appointment:{appointment.pk}:{key}", title, message)


def timeline(capture):
    result = {}
    rows = sorted(capture.deliveries.all(), key=lambda row: (row.created_at, row.pk))
    for row in rows:
        if row.channel not in {"email", "whatsapp"}:
            continue
        meta = row.attachment
        if meta.get("kind") not in {"owner_notice", "capture_contract"}:
            continue
        notice = "approval" if meta.get("kind") == "capture_contract" else meta.get("notice")
        identity = (meta.get("event_identity") if notice == "update" else
                    f"published:{meta.get('publication_event') or meta.get('agreement_id')}" if notice == "published" else
                    f"approval:{meta.get('reviewed_at') or meta.get('approval', {}).get('reviewed_at')}")
        if identity not in result:
            result[identity] = {"id": identity, "title": meta.get("update_title") or row.subject,
                                "message": meta.get("public_message", ""),
                                "created_at": meta.get("occurred_at") or row.created_at.isoformat(),
                                "notice": notice, "channels": []}
        # A retry updates the same delivery; one current result per channel per event.
        result[identity]["channels"] = [item for item in result[identity]["channels"] if item["channel"] != row.channel]
        result[identity]["channels"].append({"channel": row.channel, "notice": notice, "status": row.status})
    return sorted(result.values(), key=lambda item: datetime.fromisoformat(item["created_at"]), reverse=True)


def property_activity(property_id, identity, title, message):
    from datalayer.models import Capture
    capture = Capture.objects.filter(property_id=property_id).first()
    if capture:
        update(capture, identity, title, message)


def appointment_requested(appointment, operation):
    from datalayer.appointments import visit_time
    changes = {'create': 'visitar tu inmueble', 'move': 'reprogramar una visita',
               'cancel': 'cancelar una visita', 'restore': 'recuperar el horario de una visita',
               'accept': 'confirmar el horario de una visita'}
    action = changes.get(operation.action)
    if action:
        property_activity(appointment.property_id, f'appointment-request:{operation.pk}',
            'Recibimos una solicitud sobre una cita',
            f'Recibimos una solicitud para {action}. Horario de referencia: {visit_time(operation.start, operation.end)}, hora de Guadalajara. El cambio todavía no está confirmado; te avisaremos del resultado.')


@transaction.atomic
def request_acceptance(capture):
    """Queue one immutable contract copy for this approval, never accept on an email click."""
    if capture.status != "approved":
        raise ValueError("La solicitud debe estar aprobada antes de solicitar aceptación.")
    from datalayer.capture_contract import contract_snapshot

    snapshot = contract_snapshot(capture)
    row = delivery(
        "email",
        f"capture:{capture.pk}:{capture.revision}:acceptance-request",
        capture.owner.email,
        "Tu propiedad fue aprobada: revisa el acuerdo de exclusividad",
        f"Hola, {capture.data.get('name', 'propietario')}.\n\n"
        f"Nuestro equipo aprobó tu propiedad: {snapshot['title']}.\n"
        "Adjuntamos el contrato de exclusividad de demostración. "
        "El plazo de seis meses comienza cuando lo aceptes, no al recibir este correo.\n\n"
        "Entra a Mis propiedades para revisar el acuerdo y aceptar la exclusividad:\n"
        f"{snapshot['review_url']}\n\n"
        "Si se solicita, inicia sesión con la cuenta que usaste para subir el inmueble. "
        "La liga abrirá directamente esta solicitud. Abrirla no acepta el contrato.\n\n"
        "Después de tu aceptación, el equipo podrá publicar el inmueble. "
        "Este PDF es una copia para revisión, todavía no está aceptado.\n\nMaia",
        capture,
        attachment=snapshot,
    )
    capture.deliveries.filter(
        channel="email", attachment__kind="capture_contract", status="pending"
    ).exclude(pk=row.pk).update(status="superseded", error_code="new_approval")
    approval_whatsapp(capture, snapshot)
    return row
