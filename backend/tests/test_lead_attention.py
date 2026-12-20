import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.db import close_old_connections
from django.utils import timezone

from datalayer.booking_tools import visit_tool
from datalayer.models import Advisor, Appointment, Conversation, Message, Prospect, UnconfirmedVisit
from datalayer.visit_followup import next_workday, record_options
from tests.test_appointments import setup as booking  # noqa: F401
from tests.test_increment import browser, post
from tests.test_prospects import staff_browser

pytestmark = pytest.mark.django_db(transaction=True)


def test_silence_from_friday_expires_monday_and_review_is_specific(request, monkeypatch):
    conv, prop, _, _ = request.getfixturevalue("booking")
    friday = datetime(2027, 1, 15, 10, tzinfo=ZoneInfo("America/Mexico_City"))
    now = friday
    monkeypatch.setattr(timezone, "now", lambda: now)
    staff, csrf, _ = staff_browser()
    first = Message.objects.create(conversation=conv, role="assistant", text="Viernes a las 11.")
    record_options(conv, first, {prop.pk: [{"start": friday.isoformat()}]})
    monday = friday + timedelta(days=3)
    assert next_workday(friday) == monday

    def pending():
        return [
            t
            for t in staff.get("/api/crm/pending-work").json()
            if t["action"] == "unconfirmed_visit"
        ]

    now = monday - timedelta(seconds=1)
    assert not pending()
    now = monday
    assert [t["visit_offer_message"] for t in pending()] == [first.pk]
    newer = Message.objects.create(conversation=conv, role="assistant", text="Martes a las 11.")
    record_options(conv, newer, {prop.pk: [{"start": monday.isoformat()}]})
    now += timedelta(days=1)
    result = post(
        staff,
        f"/api/crm/conversations/{conv.pk}/review-visit",
        {"property_id": prop.pk, "message_id": first.pk, "outcome": "Revisión anterior"},
        csrf,
    )
    assert result.json() == {"reviewed": False}
    assert [t["visit_offer_message"] for t in pending()] == [newer.pk]
    assert not Appointment.objects.exists()


def test_assigned_advisor_can_answer_after_marking_attending(request):
    conv, _, _, _ = request.getfixturevalue("booking")
    staff, csrf, user = staff_browser()
    outsider, outsider_headers, other = staff_browser()
    for actor in (user, other):
        actor.crm_role = "advisor"
        actor.save(update_fields=["crm_role"])
    Advisor.objects.create(user=other, name="Otro asesor")
    owner = conv.prospect.advisor
    owner.user = user
    owner.save()
    conv.human_requested = True
    conv.save()
    prospect = conv.prospect
    update = {
        "name": prospect.name,
        "advisor_id": owner.pk,
        "status": "attending",
        "criteria": {},
        "next_step": "Responder en el chat",
        "automation_paused": True,
    }
    assert (
        staff.put(
            f"/api/crm/prospects/{prospect.pk}",
            data=json.dumps(update),
            content_type="application/json",
            **csrf,
        ).status_code
        == 200
    )
    body = {"text": "Ya estoy atendiendo tu solicitud.", "request_id": str(uuid.uuid4())}
    path = f"/api/crm/conversations/{conv.pk}/reply"
    assert post(outsider, path, body, outsider_headers).status_code == 403
    for _ in range(2):
        assert post(staff, path, body, csrf).status_code == 200
    assert conv.messages.filter(kind="advisor_reply").count() == 1
    conv.refresh_from_db()
    assert not conv.human_requested
    assert post(staff, path, {**body, "text": "Otro texto"}, csrf).status_code == 409


def test_two_independent_leads_confirm_same_slot(request):
    first, prop, _, start = request.getfixturevalue("booking")
    phone = "+523312345611"
    second = Conversation.objects.create(
        browser_id=uuid.uuid4(),
        prospect=Prospect.objects.create(phone=phone),
        declared_phone=phone,
        verified_phone=phone,
        phone_verified_at=timezone.now(),
    )
    clients = []
    for conv in (first, second):
        client, csrf = browser()
        conv.browser_id = client.session["browser_id"]
        conv.save()
        proposal = visit_tool(
            conv.pk,
            conv.revision,
            "prepare_visit",
            {"action": "create", "property_id": prop.pk, "start": start.isoformat()},
        )["proposal"]
        message = Message.objects.create(
            conversation=conv,
            role="assistant",
            text="Confirma el horario.",
            presentation=[{"kind": "visit", "proposal_id": proposal["id"]}],
        )
        record_options(conv, message, {}, proposal)
        clients.append((client, csrf, conv.pk, proposal["id"]))

    def confirm(case):
        client, csrf, conv_id, proposal_id = case
        try:
            return post(
                client,
                f"/api/conversations/{conv_id}/visits/confirm",
                {"confirmed": True, "proposal_id": proposal_id},
                csrf,
            ).status_code
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(confirm, clients))
    assert sorted(outcomes)[0] == 200 and sorted(outcomes)[1] in (409, 422)
    assert Appointment.objects.count() == 1
    client, csrf, loser, _ = clients[next(i for i, status in enumerate(outcomes) if status != 200)]
    assert UnconfirmedVisit.objects.get().conversation_id == loser
    conv = Conversation.objects.get(pk=loser)
    alternative = visit_tool(
        loser,
        conv.revision,
        "prepare_visit",
        {
            "action": "create",
            "property_id": prop.pk,
            "start": (start + timedelta(hours=1)).isoformat(),
        },
    )["proposal"]
    assert confirm((client, csrf, loser, alternative["id"])) == 200
    assert Appointment.objects.values("conversation_id").distinct().count() == 2
    assert not UnconfirmedVisit.objects.exists()
