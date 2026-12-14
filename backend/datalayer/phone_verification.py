"""Phone possession proofs, bound to a caller. Never persist or log clear codes."""

import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from datalayer.models import AccountThrottle, Conversation, PhoneVerification, User


class VerificationError(ValueError):
    def __init__(self, detail, status=422):
        super().__init__(detail)
        self.status = status


def fingerprint(value):
    return salted_hmac("phone-verification", value, algorithm="sha256").hexdigest()


def owner_verified(user):
    return bool(
        user.phone
        and user.phone_verified_at
        and user.verified_phone == user.phone
        and evidence_allowed(user)
    )


def simulated():
    return bool(settings.DEBUG and settings.PHONE_VERIFICATION_SIMULATED)


def evidence_allowed(row):
    return not row.phone_verification_simulated or simulated()


def development_code(item):
    # Reproducible only in explicit development mode, without storing a clear code.
    return f"{int(fingerprint('simulation:' + str(item.pk)), 16) % 1_000_000:06d}"


def contact_verified(conversation):
    if conversation.channel == "whatsapp" and conversation.last_whatsapp_at:
        from datalayer.prospects import normalize_phone
        from datalayer.whatsapp import canonical_number

        return (
            normalize_phone("+" + canonical_number(conversation.whatsapp_sender))
            == conversation.declared_phone
        )
    return bool(
        conversation.declared_phone
        and conversation.phone_verified_at
        and conversation.verified_phone == conversation.declared_phone
        and evidence_allowed(conversation)
    )


def lock_limits(subject, phone, ip_hash):
    now = timezone.now()
    rows = []
    # Stable order also serializes requests across sessions for the same recipient.
    for value in sorted({"subject:" + subject, "phone:" + phone, "ip:" + ip_hash}):
        row, _ = AccountThrottle.objects.select_for_update().get_or_create(
            key=fingerprint("otp:" + value), defaults={"started_at": now}
        )
        if row.started_at <= now - timedelta(minutes=15):
            row.started_at, row.count = now, 0
            row.save()
        rows.append((row, 50 if value.startswith("ip:") else 5))
    return rows


def check_blocked(rows):
    if any(row.count >= limit for row, limit in rows):
        raise VerificationError("Demasiados códigos incorrectos. Espera 15 minutos.", 429)


def start(subject, phone, purpose, ip_hash):
    from worker.phone_verification import configured, send

    mock = simulated()
    if not mock and not configured():
        raise VerificationError(
            "La verificación por WhatsApp aún no está disponible. Tu avance se conserva.", 503
        )
    now = timezone.now()
    code = f"{secrets.randbelow(1_000_000):06d}"
    with transaction.atomic():
        check_blocked(lock_limits(subject, phone, ip_hash))
        for field, value in (("subject", subject), ("phone", phone), ("ip_hash", ip_hash)):
            history = PhoneVerification.objects.filter(**{field: value})
            limits = (
                ((60, 30), (3600, 300), (86400, 1000))
                if field == "ip_hash"
                else ((60, 1), (3600, 5), (86400, 10))
            )
            for seconds, limit in limits:
                if history.filter(created_at__gt=now - timedelta(seconds=seconds)).count() >= limit:
                    raise VerificationError(
                        "Alcanzaste el límite de envíos. Espera antes de solicitar otro código.",
                        429,
                    )
        PhoneVerification.objects.filter(subject=subject, consumed_at=None).update(
            consumed_at=now, digest=""
        )
        item = PhoneVerification(
            subject=subject,
            phone=phone,
            purpose=purpose,
            ip_hash=ip_hash,
            simulated=mock,
            expires_at=now + timedelta(minutes=5),
        )
        if mock:
            code = development_code(item)
        item.digest = fingerprint(f"{item.pk}:{code}")
        item.save()
    # Synchronous, bounded HTTP, outside the transaction. Only the digest is durable.
    # A crash leaves 'sending'; no automatic retry can duplicate a possibly accepted send.
    status = "simulated" if mock else send(phone, code)
    PhoneVerification.objects.filter(pk=item.pk).update(status=status)
    item.status = status
    return output(item)


def output(item):
    status = item.status
    if status == "sending" and item.created_at < timezone.now() - timedelta(seconds=30):
        status = "uncertain"
    if item.expires_at <= timezone.now():
        status = "expired"
    result = {
        "id": str(item.pk),
        "status": status,
        "expires_at": item.expires_at.isoformat(),
        "resend_at": (item.created_at + timedelta(seconds=60)).isoformat(),
    }
    if item.simulated and simulated():
        result["simulated"] = True
        if item.digest and not item.consumed_at and item.expires_at > timezone.now():
            result["development_code"] = development_code(item)
    return result


def owner_subject(owner, browser):
    return fingerprint(
        f"owner:{owner.pk}:{browser}:{owner.phone}:{owner.get_session_auth_hash()}"
    )


def contact_subject(conversation, browser):
    return fingerprint(
        f"contact:{conversation.pk}:{browser}:{conversation.phone_verification_version}"
    )


def confirm_owner(owner, browser, verification_id, code):
    """Accept owner evidence and consume its challenge in one transaction."""
    def accept(phone, *, simulated=False):
        user = User.objects.select_for_update().get(pk=owner.pk)
        if (
            user.phone != owner.phone
            or user.get_session_auth_hash() != owner.get_session_auth_hash()
        ):
            raise VerificationError("Vuelve a iniciar sesión para continuar.", 401)
        old_phone = user.phone
        user.phone, user.verified_phone, user.phone_verified_at = (
            phone,
            phone,
            timezone.now(),
        )
        user.phone_verification_simulated = simulated
        user.save(
            update_fields=[
                "phone",
                "verified_phone",
                "phone_verified_at",
                "phone_verification_simulated",
            ]
        )
        if old_phone != phone:
            from datalayer.deliveries import delivery

            delivery(
                "email",
                f"phone-change:{verification_id}",
                user.email,
                "Cambió tu celular en Maia",
                "Se verificó un nuevo celular para tu cuenta. Si no hiciste este cambio, recupera tu contraseña y contacta al equipo de Maia.",
            )

    _confirm(owner_subject(owner, browser), verification_id, code, accept)


def confirm_contact(conversation, browser, verification_id, code, contact_data):
    """Register the contact only while its identity and proof remain current."""
    from datalayer.prospects import normalize_phone

    def accept(phone, *, simulated=False):
        current = Conversation.objects.select_for_update().get(pk=conversation.pk)
        if current.phone_verification_version != conversation.phone_verification_version:
            raise VerificationError("El número cambió. Solicita otro código.")
        if current.contact_candidate.get("phone") != phone:
            raise VerificationError("El número cambió. Solicita otro código.")
        if normalize_phone(contact_data.phone) != phone:
            raise VerificationError("El número cambió. Solicita otro código.")
        current.verified_phone, current.phone_verified_at = phone, timezone.now()
        current.phone_verification_simulated = simulated
        current.save(
            update_fields=[
                "verified_phone",
                "phone_verified_at",
                "phone_verification_simulated",
            ]
        )
        from datalayer.prospects import confirm_contact

        confirm_contact(current.pk, browser, contact_data)

    _confirm(contact_subject(conversation, browser), verification_id, code, accept)


def _confirm(subject, verification_id, code, callback):
    # Do not raise inside the transaction after incrementing failed attempts.
    failure = None
    with transaction.atomic():
        candidate = PhoneVerification.objects.filter(pk=verification_id, subject=subject).first()
        if not candidate:
            raise VerificationError("Solicita un código desde esta sesión.")
        rows = lock_limits(subject, candidate.phone, candidate.ip_hash)
        check_blocked(rows)
        item = PhoneVerification.objects.select_for_update().get(pk=candidate.pk)
        now = timezone.now()
        if (
            item.consumed_at
            or (item.simulated and not simulated())
            or item.expires_at <= now
            or item.status not in {"sent", "uncertain", "sending", "simulated"}
        ):
            raise VerificationError("El código venció o ya no está disponible. Solicita otro.")
        if not constant_time_compare(item.digest, fingerprint(f"{item.pk}:{code}")):
            for row, limit in rows:
                row.count += 1
                if row.count == limit:
                    row.started_at = now
                row.save()
            failure = VerificationError("Código incorrecto. Revisa los seis dígitos.")
        else:
            callback(item.phone, simulated=item.simulated)
            item.consumed_at, item.digest = now, ""
            item.save(update_fields=["consumed_at", "digest"])
    if failure:
        raise failure


def maintain():
    PhoneVerification.objects.filter(expires_at__lte=timezone.now()).exclude(digest="").update(
        digest=""
    )
    PhoneVerification.objects.filter(created_at__lt=timezone.now() - timedelta(days=2)).delete()
