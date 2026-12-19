"""Confirm and replay a visit through the original browser session in F2."""

import os
from datetime import timedelta

from django.conf import settings
from django.contrib.sessions.models import Session
from django.test import Client
from django.utils import timezone
from followup_seed import prepare
from procrastinate.contrib.django.models import ProcrastinateJob

from datalayer.appointments import LOCAL
from datalayer.models import AppointmentOperation, AppointmentProposal, Conversation, Property, User

database = settings.DATABASES["default"]
if (database["NAME"], database["HOST"]) != ("maia_e2e", "db"):
    raise RuntimeError("F2 requires the isolated database")

expected = os.environ.get("MAIA_F2_EXPECTED")
browser = Client(enforce_csrf_checks=True, HTTP_HOST="backend")
if expected:
    browser.cookies[settings.SESSION_COOKIE_NAME] = Session.objects.get().session_key

session = browser.get("/api/session")
assert session.status_code == 200
if expected:
    proposal = AppointmentProposal.objects.get()
    operation = AppointmentOperation.objects.get(request_id=proposal.pk)
    jobs = ProcrastinateJob.objects.filter(
        task_name="process_appointment", args__operation_id=str(operation.pk)
    )
    original_jobs = set(jobs.values_list("pk", flat=True))
    assert original_jobs
else:
    conversation = Conversation.objects.create(browser_id=browser.session["browser_id"])
    prepare(conversation.pk, False)
    prop = Property.objects.get(title="Casa E2E con agenda")
    start = (timezone.now().astimezone(LOCAL) + timedelta(days=3)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    while start.weekday() >= 5:
        start += timedelta(days=1)
    proposal = AppointmentProposal.objects.create(
        conversation=conversation,
        property=prop,
        advisor=prop.advisor,
        start=start,
        end=start + timedelta(minutes=prop.visit_duration),
    )

path = f"/api/conversations/{proposal.conversation_id}"
response = browser.post(
    f"{path}/visits/confirm",
    {"proposal_id": str(proposal.pk), "confirmed": True},
    content_type="application/json",
    HTTP_X_CSRFTOKEN=session.json()["csrf_token"],
)
assert response.status_code == 200, response.content
replayed = response.json()["appointment"]

if expected:
    assert replayed["id"] == str(operation.appointment_id)
    assert set(jobs.values_list("pk", flat=True)) == original_jobs
    status, operation_status = expected.split("|")
    visit = {"id": replayed["id"], "status": status, "operation_status": operation_status}

    own = browser.get(path)
    assert own.status_code == 200, own.content
    advisor = Client(HTTP_HOST="backend")
    advisor.force_login(User.objects.get(email="calendar@maia-e2e.invalid"))
    crm = advisor.get("/api/crm/appointments")
    assert crm.status_code == 200, crm.content

    for visits in (own.json()["appointments"], crm.json()):
        assert len(visits) == 1, visits
        assert {key: visits[0][key] for key in visit} == visit, visits
    print("La sesión original y el CRM muestran la misma cita tras repetir la confirmación")
