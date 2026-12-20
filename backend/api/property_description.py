import logging

import anthropic
from django.conf import settings
from django.http import JsonResponse

from api.capture import body, endpoint, throttle
from harness.property_description import description_facts, suggest_description

logger = logging.getLogger(__name__)


@endpoint
def suggestion(request):
    if request.method != "POST":
        return JsonResponse({"detail": "Método no permitido"}, status=405, headers={"Allow": "POST"})
    facts = description_facts(body(request))
    if not settings.ANTHROPIC_API_KEY:
        return JsonResponse({"detail": "Maia aún no puede sugerir descripciones en este entorno."}, status=503)
    if blocked := throttle(request, "property-description"):
        return blocked
    try:
        draft = suggest_description(facts)
    except anthropic.APIError as exc:
        logger.warning("Description suggestion unavailable error=%s", type(exc).__name__)
        draft = ""
    if not draft or len(draft) > 5000:
        return JsonResponse({"detail": "Maia no pudo preparar la sugerencia. Intenta de nuevo."}, status=503)
    return JsonResponse({"description": draft})
