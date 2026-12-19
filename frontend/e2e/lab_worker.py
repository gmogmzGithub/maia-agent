"""Run the real queue worker against the synthetic provider in the isolated lab."""

import django
import httpx
from django.conf import settings
from django.core.management import execute_from_command_line

django.setup()

from worker import whatsapp  # noqa: E402

if settings.DATABASES["default"]["NAME"] != "maia_e2e":
    raise RuntimeError("The simulated worker belongs to the isolated lab")

settings.WHATSAPP_ACCESS_TOKEN = "e2e-synthetic-token"
settings.WHATSAPP_PHONE_NUMBER_ID = "followup-e2e"
settings.WHATSAPP_API_VERSION = "v25.0"


def synthetic_whatsapp(method, path, *, client=None, payload=None):
    if method != "POST" or path != "followup-e2e/messages":
        raise ValueError("Unexpected synthetic WhatsApp request")
    return httpx.post("http://model:8080/whatsapp/followup-e2e/messages", json=payload, timeout=35)


whatsapp.request = synthetic_whatsapp
execute_from_command_line(["manage.py", "procrastinate", "worker", "--concurrency=2"])
