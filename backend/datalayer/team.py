"""Single-use invitations preserve existing owner identities."""
import uuid

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.core.validators import validate_email
from django.db import transaction
from django.utils import timezone

from datalayer.access import administrator
from datalayer.models import Advisor, User

SALT = 'maia.team.invitation.v1'


@transaction.atomic
def invite(actor, advisor_id, email):
    if not administrator(actor):
        raise PermissionDenied
    row = Advisor.objects.select_for_update().get(pk=advisor_id)
    email = str(email).strip().casefold()
    validate_email(email)
    if row.user_id or Advisor.objects.filter(user__email=email).exclude(pk=row.pk).exists():
        raise ValueError('Este asesor o esta cuenta ya tiene un vínculo. Revisa los accesos.')
    row.invitation_email, row.invitation_nonce, row.invited_at = email, uuid.uuid4(), timezone.now()
    row.save(update_fields=['invitation_email', 'invitation_nonce', 'invited_at'])
    token = signing.dumps({'advisor': row.pk, 'email': email, 'nonce': str(row.invitation_nonce)}, salt=SALT)
    from datalayer.deliveries import delivery
    delivery('email', f'team:{row.pk}:{row.invitation_nonce}', email, 'Tu acceso al equipo de Maia',
             f'{row.name}, configura tu acceso individual. El enlace vence en 24 horas.\n{settings.PUBLIC_BASE_URL}/equipo/invitacion?token={token}',
             attachment={'kind': 'team_invitation', 'advisor_id': row.pk, 'nonce': str(row.invitation_nonce), 'review_url': f'{settings.PUBLIC_BASE_URL}/equipo/invitacion?token={token}'})
    return {'ok': True, 'detail': 'Invitación preparada para envío por email. Vence en 24 horas.'}


def invitation(token, *, lock=False):
    value = signing.loads(token, salt=SALT, max_age=24 * 3600)
    rows = Advisor.objects.select_for_update() if lock else Advisor.objects
    return rows.get(pk=value['advisor'], invitation_email=value['email'], invitation_nonce=value['nonce'], user__isnull=True)


@transaction.atomic
def accept(token, password):
    row = invitation(token, lock=True)
    user = User.objects.select_for_update().filter(email=row.invitation_email).first()
    if user:
        authenticated = authenticate(username=user.email, password=password)
        if not authenticated or authenticated.pk != user.pk:
            raise ValueError('Esta cuenta ya existe. Usa su contraseña actual para vincularla.')
    else:
        user = User(email=row.invitation_email)
        validate_password(password, user=user)
        user.set_password(password)
    if user.pk and Advisor.objects.filter(user=user).exclude(pk=row.pk).exists():
        raise ValueError('Esta cuenta ya corresponde a otro asesor.')
    if not user.is_active:
        raise ValueError('Esta cuenta está desactivada. Contacta al administrador.')
    if not administrator(user):
        user.is_staff, user.crm_role = True, 'advisor'
    user.email_verified_at = user.email_verified_at or timezone.now()
    user.save()
    row.user, row.invitation_nonce = user, None
    row.save(update_fields=['user', 'invitation_nonce'])
    return user
