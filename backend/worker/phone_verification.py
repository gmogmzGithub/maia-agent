"""Authentication-only transport. No conversations, agent messages or follow-up consent."""

from django.conf import settings

from worker import whatsapp


def configured():
    return bool(whatsapp.configured() and settings.WHATSAPP_AUTH_TEMPLATE)


def send(phone, code, *, client=None):
    from datalayer.whatsapp import canonical_number

    parameter = {"type": "text", "text": code}
    payload = {
        "messaging_product": "whatsapp",
        "to": canonical_number(phone.lstrip("+")),
        "type": "template",
        "template": {
            "name": settings.WHATSAPP_AUTH_TEMPLATE,
            "language": {"code": settings.WHATSAPP_AUTH_LANGUAGE},
            "components": [
                {"type": "body", "parameters": [parameter]},
                {"type": "button", "sub_type": "url", "index": "0", "parameters": [parameter]},
            ],
        },
    }
    try:
        response = whatsapp.request(
            "POST", settings.WHATSAPP_PHONE_NUMBER_ID + "/messages", payload=payload, client=client
        )
        if 400 <= response.status_code < 500:
            return "failed"
        if response.is_success:
            identifier = response.json().get("messages", [{}])[0].get("id")
            if isinstance(identifier, str) and identifier.strip() and len(identifier) <= 256:
                return "sent"
    except Exception:
        # Do not expose provider bodies, recipient or code in errors or logs.
        pass
    return "uncertain"
