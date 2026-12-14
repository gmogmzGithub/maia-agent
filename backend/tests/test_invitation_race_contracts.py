"""An invitation never replaces an existing team identity."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from datalayer import team
from datalayer.models import Advisor, CaptureDelivery, User

pytestmark = pytest.mark.django_db(transaction=True)


def test_only_administrator_can_invite_and_linked_identity_cannot_be_invited_twice():
    admin = User.objects.create_user("admin@example.test", is_staff=True, crm_role="admin")
    outsider = User.objects.create_user("owner@example.test")
    advisor = Advisor.objects.create(name="Asesor")
    with pytest.raises(PermissionDenied):
        team.invite(outsider, advisor.pk, outsider.email)
    advisor.user = outsider
    advisor.save()
    with pytest.raises(ValueError, match="vínculo"):
        team.invite(admin, advisor.pk, outsider.email)
    assert not CaptureDelivery.objects.exists()


def test_invitation_rejects_identity_linked_after_issue():
    admin = User.objects.create_user("admin@example.test", is_staff=True, crm_role="admin")
    user = User.objects.create_user("advisor@example.test", "long-safe-password-for-test")
    advisor = Advisor.objects.create(name="Invitado")
    team.invite(admin, advisor.pk, user.email)
    token = CaptureDelivery.objects.get().body.split("token=")[1]
    original = Advisor.objects.create(name="Original", user=user)
    with pytest.raises(ValueError, match="otro asesor"):
        team.accept(token, "long-safe-password-for-test")
    advisor.refresh_from_db()
    original.refresh_from_db()
    assert advisor.user_id is None and advisor.invitation_nonce is not None
    assert original.user_id == user.pk


def test_new_invitation_rejects_weak_password_without_creating_identity():
    admin = User.objects.create_user("admin@example.test", is_staff=True, crm_role="admin")
    advisor = Advisor.objects.create(name="Invitado")
    team.invite(admin, advisor.pk, "new@example.test")
    token = CaptureDelivery.objects.get().body.split("token=")[1]
    with pytest.raises(ValidationError):
        team.accept(token, "123")
    assert not User.objects.filter(email="new@example.test").exists()
    advisor.refresh_from_db()
    assert advisor.invitation_nonce is not None
