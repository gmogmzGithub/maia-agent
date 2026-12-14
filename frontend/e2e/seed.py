"""Prepare synthetic identities inside the disposable browser-test database."""

from django.conf import settings
from django.utils import timezone

from datalayer.models import Advisor, CalendarConnection, Property, User
from worker.google_calendar import encrypt

database = settings.DATABASES["default"]
if (
    database["NAME"] != "maia_e2e"
    or database["HOST"] != "db"
    or settings.PUBLIC_BASE_URL != "http://127.0.0.1:13000"
    or not settings.PHONE_VERIFICATION_SIMULATED
):
    raise RuntimeError("Browser-test seed requires the isolated Compose stack")

for name, phone in (("owner", "+523312345678"), ("other", "+523312345679")):
    User.objects.create_user(
        f"{name}@maia-e2e.invalid",
        "only-for-maia-e2e",
        phone=phone,
        verified_phone=phone,
        phone_verification_simulated=True,
        phone_verified_at=timezone.now(),
        email_verified_at=timezone.now(),
    )
User.objects.create_user(
    "admin@maia-e2e.invalid", "only-for-maia-e2e", is_staff=True, crm_role="admin"
)
Advisor.objects.create(name="Asesor de pruebas E2E", is_default=True)

advisor = Advisor.objects.get(is_default=True)
advisor.user = User.objects.create_user(
    "advisor@maia-e2e.invalid", "only-for-maia-e2e", is_staff=True, crm_role="advisor"
)
advisor.save(update_fields=["user"])
Property.objects.create(
    title="Casa de prueba para visita",
    operation="rent",
    kind="house",
    municipality="Tonalá",
    neighborhood="Centro",
    price=12000,
    published=True,
    advisor=advisor,
)

for account, title in (
    ("calendar", "Casa E2E con agenda"),
    ("calendar-recovery", "Casa E2E con respuesta perdida"),
):
    calendar_user = User.objects.create_user(
        f"{account}@maia-e2e.invalid", "only-for-maia-e2e", is_staff=True, crm_role="advisor"
    )
    calendar_advisor = Advisor.objects.create(name="Asesor con agenda E2E", user=calendar_user)
    CalendarConnection.objects.create(
        advisor=calendar_advisor,
        email=calendar_user.email,
        subject=account,
        credentials=encrypt(
            {
                "access_token": "calendar-e2e-token",
                "expires_at": timezone.now().timestamp() + 7200,
            }
        ),
    )
    Property.objects.create(
        title=title,
        operation="rent",
        kind="house",
        municipality="Zapopan",
        neighborhood="Centro",
        price=12000,
        published=True,
        advisor=calendar_advisor,
    )
