"""CSRF-protected phone proof endpoints for owner accounts and browser conversations."""

import uuid

from django.http import JsonResponse
from django.shortcuts import get_object_or_404

from api.auth import browser_id
from api.capture import account_output, body, endpoint, require_owner, throttle
from datalayer import phone_verification as proofs
from datalayer.models import Conversation, PhoneVerification, User
from datalayer.prospects import normalize_phone


@endpoint
def verification(request):
    if request.method != "POST":
        return JsonResponse({}, status=405)
    try:
        data = body(request)
        purpose = data.get("purpose")
        browser = browser_id(request)
        if purpose == "owner":
            denied = require_owner(request)
            if denied:
                return denied
            subject = proofs.owner_subject(request.user, browser)
            conversation = None
        elif purpose == "contact":
            conversation = get_object_or_404(
                Conversation,
                pk=uuid.UUID(str(data.get("conversation_id", ""))),
                browser_id=browser,
                channel="website",
            )
            subject = proofs.contact_subject(conversation, browser)
        else:
            raise proofs.VerificationError("Solicitud inválida.")
        action = data.get("action")
        if action == "start":
            phone = normalize_phone(str(data.get("phone", "")))
            if purpose == "owner":
                blocked = throttle(request, "owner-phone-start")
                if blocked:
                    return blocked
                if phone != request.user.phone and not request.user.check_password(
                    str(data.get("password", ""))
                ):
                    raise proofs.VerificationError(
                        "Confirma tu contraseña para cambiar el número.", 403
                    )
            elif conversation.contact_candidate.get("phone") != phone or not (
                conversation.interest_expressed or conversation.human_requested
            ):
                raise proofs.VerificationError(
                    "Revisa primero el número en el formulario de contacto."
                )
            return JsonResponse(
                proofs.start(
                    subject,
                    phone,
                    purpose,
                    proofs.fingerprint(request.META.get("REMOTE_ADDR", "")),
                )
            )
        if action == "status":
            if not data.get("id"):
                item = (
                    PhoneVerification.objects.filter(
                        subject=subject,
                        phone=normalize_phone(str(data.get("phone", ""))),
                        consumed_at=None,
                    )
                    .order_by("-created_at")
                    .first()
                )
                return JsonResponse(
                    proofs.output(item) if item else {"id": None, "simulated": proofs.simulated()}
                )
            verification_id = uuid.UUID(str(data["id"]))
            return JsonResponse(
                proofs.output(
                    get_object_or_404(
                        PhoneVerification,
                        pk=verification_id,
                        subject=subject,
                    )
                )
            )
        if action != "confirm":
            raise proofs.VerificationError("Solicitud inválida.")
        verification_id = uuid.UUID(str(data.get("id", "")))
        contact_data = None
        if purpose == "contact":
            from datalayer.schemas import ConfirmContactInput

            contact_data = ConfirmContactInput(
                phone=str(data.get("phone", "")),
                name=str(data.get("name", "")),
                confirmed=True,
                whatsapp_followup=data.get("whatsapp_followup", False),
            )

        if purpose == "owner":
            proofs.confirm_owner(request.user, browser, verification_id, str(data.get("code", "")))
        else:
            proofs.confirm_contact(
                conversation, browser, verification_id, str(data.get("code", "")), contact_data
            )
        result = {"verified": True, "simulated": proofs.simulated()}
        if purpose == "owner":
            result["account"] = account_output(User.objects.get(pk=request.user.pk))
        else:
            from datalayer.conversations import conversation_output

            result["conversation"] = conversation_output(
                Conversation.objects.get(pk=conversation.pk)
            )
        return JsonResponse(result)
    except proofs.VerificationError as exc:
        return JsonResponse({"detail": str(exc)}, status=exc.status)
