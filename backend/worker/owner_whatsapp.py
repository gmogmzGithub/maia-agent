"""Owner utility notices, using approved templates and the existing Meta transport."""

from django.conf import settings

from datalayer.models import WhatsAppTemplate
from worker import whatsapp


def template_name(notice):
    return {
        "approval": settings.WHATSAPP_OWNER_APPROVAL_TEMPLATE,
        "published": settings.WHATSAPP_OWNER_PUBLISHED_TEMPLATE,
        "update": settings.WHATSAPP_OWNER_UPDATE_TEMPLATE,
    }.get(notice, "")



def configured(notice):
    name = template_name(notice)
    return bool(
        whatsapp.configured()
        and name
        and WhatsAppTemplate.objects.filter(
            name=name,
            language=settings.WHATSAPP_OWNER_LANGUAGE,
            status="APPROVED",
        ).exists()
    )


def send(row, *, client=None):
    from datalayer.whatsapp import canonical_number

    parameters = [row.attachment["title"]]
    if row.attachment["notice"] == "update":
        parameters += [row.attachment["public_message"], row.attachment["when"]]
    payload = {
        "messaging_product": "whatsapp",
        "to": canonical_number(row.recipient.lstrip("+")),
        "type": "template",
        "biz_opaque_callback_data": f"capture:{row.pk}:{row.attachment['send_token']}",
        "template": {
            "name": template_name(row.attachment["notice"]),
            "language": {"code": settings.WHATSAPP_OWNER_LANGUAGE},
            "components": [
                {"type": "body", "parameters": [{"type": "text", "text": value} for value in parameters]},
                {
                    "type": "button",
                    "sub_type": "url",
                    "index": "0",
                    "parameters": [{"type": "text", "text": row.attachment["button_value"]}],
                },
            ],
        },
    }
    response = whatsapp.request(
        "POST", settings.WHATSAPP_PHONE_NUMBER_ID + "/messages", payload=payload, client=client
    )
    if 400 <= response.status_code < 500:
        return "failed", whatsapp.provider_error(response), ""
    if response.is_success:
        identifier = response.json().get("messages", [{}])[0].get("id")
        if isinstance(identifier, str) and identifier.strip() and len(identifier) <= 128:
            return "sent", "", identifier
    return "uncertain", "send_result_unknown", ""


def supports(name, components):
    import re
    targets = {
        settings.WHATSAPP_OWNER_APPROVAL_TEMPLATE: "/propietarios?capture={{1}}",
        settings.WHATSAPP_OWNER_PUBLISHED_TEMPLATE: "/propiedades/{{1}}",
        settings.WHATSAPP_OWNER_UPDATE_TEMPLATE: "/propietarios?capture={{1}}",
    }
    if not name or name not in targets or len(components) != 2:
        return False
    body = next((part for part in components if part.get("type") == "BODY"), {})
    buttons = next((part.get("buttons", []) for part in components if part.get("type") == "BUTTONS"), [])
    return bool(re.findall(r"\{\{(.*?)\}\}", body.get("text", "")) == (["1", "2", "3"] if name == settings.WHATSAPP_OWNER_UPDATE_TEMPLATE else ["1"])
                and len(buttons) == 1 and buttons[0].get("type") == "URL"
                and buttons[0].get("url") == settings.PUBLIC_BASE_URL.rstrip("/") + targets[name])
