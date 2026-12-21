"""Translate known CRM routes to the shared responsibility policy; deny unknown routes."""

import json
import re

from django.core.exceptions import ObjectDoesNotExist, PermissionDenied, ValidationError
from django.http import JsonResponse

from datalayer.access import Access
from datalayer.models import (
    Appointment,
    Capture,
    Closing,
    Conversation,
    Notification,
    Property,
    Prospect,
    WhatsAppDelivery,
)

READ_CAPABILITIES = {
    "captures",
    "properties",
    "advisors",
    "configuration",
    "prospects",
    "requests",
    "appointments",
    "attention",
    "pending-work",
    "booking-policy",
    "followup-policy",
    "whatsapp/templates",
    "whatsapp/review",
    "closings",
    "analytics/metrics",
}
RESOURCE_ROUTES = [
    (r"captures/([^/]+)", Capture, "capture"),
    (r"properties/(\d+)(?:/(?:publication|visits|result|participants))?", Property, "property"),
    (r"prospects/(\d+)(?:/followup)?", Prospect, "prospect"),
    (r"conversations/([^/]+)(?:/(?:pause|reply|review-visit))?", Conversation, "conversation"),
    (r"appointments/([^/]+)/change", Appointment, "appointment"),
    (r"closings/([0-9a-fA-F-]{36})(?:/(?:preview|actions))?", Closing, "closing"),
    (r"closings/offers/(\d+)/proposal", Property, "property"),
]


def authorize(request, access):
    path = request.path.removeprefix("/api/crm/").rstrip("/")
    read = request.method == "GET"
    if read and path in READ_CAPABILITIES:
        return
    data = (
        json.loads(request.body or "{}")
        if not read and request.content_type == "application/json"
        else {}
    )
    if not isinstance(data, dict):
        raise PermissionDenied
    access.require_assignment(data.get("advisor_id"))
    if read and re.fullmatch(r"properties/\d+/visits", path):
        return
    for pattern, model, kind in RESOURCE_ROUTES:
        match = re.fullmatch(pattern, path)
        if match:
            row = model.objects.get(pk=match[1])
            access.require_record(row, kind)
            access.require_contacts(
                data, row.pk if kind == "property" else row.offer_id if kind == "closing" else None
            )
            return
    match = re.fullmatch(r"advisors/(\d+)/calendar(?:/(?:connect|confirm|disconnect))?", path)
    if match:
        access.require_calendar(match[1])
        return
    if path == "properties" and request.method == "POST":
        access.require_property_creation(data.get("advisor_id"))
        return
    if path in {"appointments", "appointments/options"}:
        values = request.GET if read else data
        access.require_appointment(
            Conversation.objects.get(pk=values.get("conversation_id")),
            Property.objects.get(pk=values.get("property_id")),
        )
        return
    if path == "closings" and request.method == "POST":
        access.require_closing_creation(data.get("offer_id"), data.get("physical_property_id"))
        access.require_contacts(data, data.get("offer_id"))
        return
    if path == "closings/searches":
        access.require_searches(request.GET.get("prospect_id"))
        return
    match = re.fullmatch(r"notifications/(\d+)/retry", path)
    if match:
        access.require_notification(Notification.objects.get(pk=match[1]))
        return
    for pattern, model in [
        (r"whatsapp/deliveries/([^/]+)/retry", WhatsAppDelivery),
    ]:
        match = re.fullmatch(pattern, path)
        if match:
            access.require_record(model.objects.get(pk=match[1]).conversation, "conversation")
            return
    raise PermissionDenied


class CRMAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        access = Access(request.user)
        if request.path.startswith("/api/crm/") and access.staff and not access.administrator():
            try:
                if not access.advisor_id:
                    raise PermissionDenied
                authorize(request, access)
            except (PermissionDenied, ObjectDoesNotExist, ValueError, ValidationError, TypeError):
                return JsonResponse(
                    {"detail": "No tienes acceso a esta operación o expediente."}, status=403
                )
        return self.get_response(request)
