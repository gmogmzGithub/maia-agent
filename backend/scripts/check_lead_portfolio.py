"""Virtual-month portfolio exercise. Run with pytest against a disposable PostgreSQL server."""

import asyncio
import hashlib
import hmac
import json
import os
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from django.conf import settings
from django.test import Client
from django.utils import timezone

from datalayer.booking_tools import visit_tool
from datalayer.followups import maintain
from datalayer.models import (
    Advisor,
    Appointment,
    CalendarConnection,
    Conversation,
    FollowupAttempt,
    Property,
    WhatsAppDelivery,
    WhatsAppEvent,
    WhatsAppTemplate,
)
from datalayer.whatsapp import process_event
from harness.runtime import attend
from tests.test_appointments import Calendar
from tests.test_followups import Model, payload
from tests.test_increment import (  # noqa: F401
    ScriptedClient,
    browser,
    close_async_connections,
    post,
    response,
    tool,
)
from tests.test_prospects import register, staff_browser
from worker.appointments import process as process_visit
from worker.followups import process
from worker.whatsapp import deliver

pytestmark = pytest.mark.django_db(transaction=True)
START = datetime(2027, 1, 11, 9, tzinfo=ZoneInfo("America/Mexico_City"))
SCENARIOS = (
    "silencio",
    "retoma",
    "baja",
    "sin_permiso",
    "asesor",
    "sin_confirmar",
    "realizada",
    "cancelada",
    "no_asistio",
    "reprogramada",
    "respuesta_al_vencer",
    "asesor_tardio",
)
DUE = [1, 5, 7, 14, 18, 22, 26, 28]


def webhook(data):
    raw = json.dumps(data).encode()
    signature = hmac.new(settings.META_APP_SECRET.encode(), raw, hashlib.sha256).hexdigest()
    for _ in range(2):
        result = Client().post(
            "/api/whatsapp/webhook",
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256="sha256=" + signature,
        )
        assert result.status_code == 200


def whatsapp(phone, message):
    webhook(
        payload({"from": phone[1:], "timestamp": str(int(timezone.now().timestamp())), **message})
    )
    event = WhatsAppEvent.objects.get(key="in:" + message["id"])
    process_event(event.pk)
    event.refresh_from_db()
    assert event.status == "processed"
    return event.conversation


def acknowledge(delivery):
    webhook(
        payload(
            status={
                "id": delivery.provider_id,
                "status": "delivered",
                "recipient_id": delivery.recipient,
                "timestamp": str(int(timezone.now().timestamp())),
            }
        )
    )
    event = WhatsAppEvent.objects.get(
        payload__kind="statuses", payload__data__id=delivery.provider_id
    )
    process_event(event.pk)
    delivery.refresh_from_db()
    assert delivery.status == "delivered"


def write(path, data):
    with path.open("a") as output:
        output.write(json.dumps(data, ensure_ascii=False, default=str) + "\n")


@pytest.mark.parametrize("size", [12, 100])
def test_portfolio(size, settings, monkeypatch, tmp_path):
    dest = Path(os.environ.get("MAIA_PORTFOLIO_EVIDENCE", tmp_path))
    ledger = dest / f"cartera-{size}-{uuid.uuid4().hex[:8]}.jsonl"
    now = START
    monkeypatch.setattr(timezone, "now", lambda: now)
    settings.META_APP_SECRET = "portfolio-test-only"
    settings.WHATSAPP_PHONE_NUMBER_ID = "pilot-number"
    settings.WHATSAPP_BUSINESS_ACCOUNT_ID = "test-account"
    settings.WHATSAPP_ACCESS_TOKEN = "synthetic"
    settings.WHATSAPP_API_VERSION = "v25.0"
    calendar = Calendar()
    monkeypatch.setattr("datalayer.appointments.GoogleCalendar", lambda _: calendar)
    template = WhatsAppTemplate.objects.create(
        name="retomar",
        language="es_MX",
        body="¿Seguimos buscando en {{1}}?",
        fields=["municipality"],
        status="APPROVED",
        enabled=True,
        synced_at=now,
    )
    staff, staff_headers, actor = staff_browser()
    advisor = Advisor.objects.create(name="Asesora de prueba", user=actor, is_default=True)
    CalendarConnection.objects.create(
        advisor=advisor, email="agenda@example.test", subject="synthetic"
    )
    prop = Property.objects.create(
        title="Casa de prueba",
        operation="rent",
        kind="house",
        municipality="Zapopan",
        price=20000,
        advisor=advisor,
        published=True,
    )

    actors = []
    received = defaultdict(list)
    faults = []
    visits = {}
    for i in range(size):
        case = SCENARIOS[i % len(SCENARIOS)]
        via = "whatsapp" if (i + i // 12) % 2 else "website"
        if case in {"sin_permiso", "asesor_tardio"}:
            via = "website"
        actors.append(dict(number=i, case=case, via=via, phone=f"+52339980{i:04d}"))
        write(ledger, {"event": "planned", **actors[-1]})

    def provider(request):
        data = json.loads(request.content)
        recipient = "+" + data["to"]
        received[recipient].append((now, data))
        return httpx.Response(
            200, json={"messages": [{"id": f"wamid.{recipient}.{len(received[recipient])}"}]}
        )

    def turn(a, text, *, first=False, human=False, zone="Zapopan", visit=False):
        msg_id = uuid.uuid4()
        if a["via"] == "whatsapp":
            conv = whatsapp(a["phone"], {"id": str(msg_id), "type": "text", "text": {"body": text}})
            a["conv"] = conv
        else:
            if first:
                client, headers = browser()
                a.update(client=client, headers=headers)
                row = post(client, "/api/conversations", {}, headers).json()
                a["conv"] = Conversation.objects.get(pk=row["id"])
            conv = a["conv"]
            result = post(
                a["client"],
                f"/api/conversations/{conv.pk}/messages",
                {"text": text, "client_message_id": str(msg_id)},
                a["headers"],
            )
            assert result.status_code == 200
        calls = [response(tool({"operation": "rent", "municipality": zone}))]
        if first:
            calls.append(
                response(
                    {
                        "type": "tool_use",
                        "name": "record_interest",
                        "id": "interest",
                        "input": {"property_ids": [prop.pk], "human_requested": human},
                    }
                )
            )
        if visit:
            calls.append(
                response(
                    {
                        "type": "tool_use",
                        "name": "visit_slots",
                        "id": "slots",
                        "input": {"property_id": prop.pk},
                    }
                )
            )
        calls.append(
            response(
                {
                    "type": "text",
                    "text": "¿Qué horario te funciona?" if visit else "Recibí tu consulta.",
                }
            )
        )
        asyncio.run(attend(str(conv.pk), ScriptedClient(calls), group_messages=False))
        conv.refresh_from_db()
        last = conv.messages.last()
        assert last.role == "assistant" and not last.is_error
        assert conv.messages.filter(role="user", text=text).exists()
        write(
            ledger,
            dict(
                event="turn",
                number=a["number"],
                conversation=conv.pk,
                day=(now - START).days,
                text=text,
                reply=last.text,
            ),
        )
        if a["via"] == "whatsapp":
            for item in WhatsAppDelivery.objects.filter(conversation=conv, status="queued"):
                deliver(item.pk, client=transport)
            delivery = WhatsAppDelivery.objects.get(message=last)
            assert (
                sum(
                    entry["biz_opaque_callback_data"] == str(delivery.pk)
                    for _, entry in received[a["phone"]]
                )
                == 1
            )
        return conv

    transport = httpx.Client(transport=httpx.MockTransport(provider))
    for a in actors:
        case = a["case"]
        visit = case in {"sin_confirmar", "realizada", "cancelada", "no_asistio", "reprogramada"}
        msg = (
            "Quiero visitar la casa en Zapopan. ¿Qué horarios tienen?"
            if visit
            else "Quiero hablar con un asesor sobre la casa."
            if case in {"asesor", "asesor_tardio"}
            else "Busco una casa en renta en Zapopan."
        )
        conv = turn(a, msg, first=True, human=case in {"asesor", "asesor_tardio"}, visit=visit)
        if a["via"] == "website":
            # Fixture for a phone already verified by its owner; no SMS is sent.
            conv = register(conv, [prop.pk], a["phone"], human=case in {"asesor", "asesor_tardio"})
            if case != "sin_permiso":
                result = a["client"].put(
                    f"/api/conversations/{conv.pk}/followup-permission",
                    data=json.dumps({"allowed": True}),
                    content_type="application/json",
                    **a["headers"],
                )
                assert result.status_code == 200
        conv.refresh_from_db()
        a["conv"] = conv
        thread = staff.get(f"/api/crm/conversations/{conv.pk}").json()
        assert thread["prospect_id"] == conv.prospect_id and thread["phone"] == a["phone"]
        if visit and case != "sin_confirmar":
            # Each group uses free slots on Tuesday/Wednesday. Read the advertised options.
            args = {"property_id": prop.pk}
            day = (START + timedelta(days=1 + a["number"] // 36)).date().isoformat()
            options = visit_tool(conv.pk, conv.revision, "visit_slots", {**args, "day": day})[
                "options"
            ]
            if not options:
                options = visit_tool(conv.pk, conv.revision, "visit_slots", args)["options"]
            start = options[0]["start"]
            proposal = visit_tool(
                conv.pk,
                conv.revision,
                "prepare_visit",
                {**args, "action": "create", "start": start},
            )["proposal"]
            if a["via"] == "website":
                for _ in range(2):
                    r = post(
                        a["client"],
                        f"/api/conversations/{conv.pk}/visits/confirm",
                        {"proposal_id": proposal["id"], "confirmed": True},
                        a["headers"],
                    )
                    assert r.status_code == 200, r.content
            else:
                whatsapp(
                    a["phone"],
                    {
                        "type": "interactive",
                        "id": str(uuid.uuid4()),
                        "interactive": {"button_reply": {"id": "visit:" + proposal["id"]}},
                    },
                )
            appt = Appointment.objects.get(conversation=conv)
            process_visit(appt.operations.get().pk, calendar)
            appt.refresh_from_db()
            assert (
                appt.status == "confirmed"
                and calendar.events[appt.google_id]["status"] == "confirmed"
            )
            visits[a["number"]] = appt
            if case in {"cancelada", "reprogramada"}:
                action = "cancel" if case == "cancelada" else "move"
                body = {"action": action, "request_id": str(uuid.uuid4()), "confirmed": True}
                if action == "move":
                    slots = visit_tool(conv.pk, conv.revision, "visit_slots", args)["options"]
                    body["start"] = next(s["start"] for s in slots if s["start"] != start)
                r = post(staff, f"/api/crm/appointments/{appt.pk}/change", body, staff_headers)
                assert r.status_code == 200, r.content
                process_visit(appt.operations.get(request_id=body["request_id"]).pk, calendar)
                appt.refresh_from_db()
                assert calendar.events[appt.google_id]["status"] == (
                    "cancelled" if action == "cancel" else "confirmed"
                )
        write(
            ledger,
            dict(
                event="registered",
                number=a["number"],
                conversation=conv.pk,
                prospect=conv.prospect_id,
                appointment=getattr(visits.get(a["number"]), "pk", None),
            ),
        )

    model = Model(template, check_history=False)
    # The advisor replies through the CRM while the inbound WhatsApp window is open.
    now = START + timedelta(hours=4)
    for a in actors:
        if a["case"] != "asesor":
            continue
        conv = a["conv"]
        pending = staff.get("/api/crm/pending-work").json()
        assert any(
            t["action"] == "attend"
            and t.get("prospect_id") == conv.prospect_id
            and t["responsible"] == advisor.name
            for t in pending
        )
        body = {
            "text": f"Soy tu asesora. Revisemos tu búsqueda {a['number']}.",
            "request_id": str(uuid.uuid4()),
        }
        for _ in range(2):
            sent = post(staff, f"/api/crm/conversations/{conv.pk}/reply", body, staff_headers)
            assert sent.status_code == 200, sent.content
        if a["via"] == "website":
            messages = a["client"].get(f"/api/conversations/{conv.pk}").json()["messages"]
            assert (
                len([m for m in messages if m["role"] == "advisor" and m["text"] == body["text"]])
                == 1
            )
        else:
            for item in WhatsAppDelivery.objects.filter(conversation=conv, status="queued"):
                deliver(item.pk, client=transport)
            assert (
                sum(
                    data.get("text", {}).get("body") == body["text"]
                    for _, data in received[a["phone"]]
                )
                == 1
            )
            conv.refresh_from_db()
            assert conv.human_requested
            acknowledge(
                WhatsAppDelivery.objects.get(conversation=conv, message__kind="advisor_reply")
            )
        conv.refresh_from_db()
        assert not conv.human_requested
        write(ledger, dict(event="advisor_reply", number=a["number"], elapsed_hours=4))
    for day in range(1, 30):
        now = START + timedelta(days=day, hours=2, minutes=5)
        if day in {12, 24}:
            # Staff sessions expire during a month, just as they do in the CRM.
            staff.force_login(actor)
        for a in actors:
            case, conv = a["case"], a["conv"]
            if day == 1 and case == "asesor_tardio":
                tasks = staff.get("/api/crm/pending-work").json()
                assert any(
                    t.get("prospect_id") == conv.prospect_id
                    and "sin respuesta tras un día hábil" in t["reason"]
                    for t in tasks
                )
                reply = {
                    "text": "Soy tu asesora. Ya retomé tu solicitud.",
                    "request_id": str(uuid.uuid4()),
                }
                r = post(staff, f"/api/crm/conversations/{conv.pk}/reply", reply, staff_headers)
                assert r.status_code == 200, r.content
                assert any(
                    m["role"] == "advisor" and m["text"] == reply["text"]
                    for m in a["client"].get(f"/api/conversations/{conv.pk}").json()["messages"]
                )
                write(ledger, dict(event="overdue_control_recovered", number=a["number"], day=day))
            if day == 1 and case == "sin_confirmar":
                tasks = staff.get("/api/crm/pending-work").json()
                match = [
                    t
                    for t in tasks
                    if t.get("prospect_id") == conv.prospect_id
                    and t["action"] == "unconfirmed_visit"
                ]
                if not match or match[0]["responsible"] != advisor.name:
                    faults.append((a["number"], case, "sin pendiente asignado", day))
                else:
                    task = match[0]
                    write(
                        ledger, dict(event="pending", number=a["number"], day=day, task=task["id"])
                    )
                    result = post(
                        staff,
                        f"/api/crm/conversations/{conv.pk}/review-visit",
                        {
                            "property_id": prop.pk,
                            "message_id": task["visit_offer_message"],
                            "outcome": "Revisé el caso; continúa el ciclo autorizado.",
                        },
                        staff_headers,
                    )
                    assert result.json()["reviewed"]
                    assert not Appointment.objects.filter(conversation=conv).exists()
            if day == 5 and case in {"baja", "respuesta_al_vencer"}:
                if case == "baja":
                    whatsapp(
                        a["phone"],
                        {"id": str(uuid.uuid4()), "type": "text", "text": {"body": "Baja"}},
                    )
                else:
                    turn(a, "Todavía me interesa Zapopan.")
            if day == 12 and case in {"retoma", "baja"}:
                turn(a, "Ya regresé. Ahora busco en Guadalajara.", zone="Guadalajara")
            appt = visits.get(a["number"])
            if appt and appt.status == "confirmed" and now >= appt.end:
                tasks = staff.get("/api/crm/pending-work").json()
                assert any(
                    t["action"] == "visit_result" and t["record_id"] == str(appt.pk) for t in tasks
                )
                outcome = "no_show" if case == "no_asistio" else "done"
                r = post(
                    staff,
                    f"/api/crm/appointments/{appt.pk}/change",
                    {"action": outcome, "confirmed": True, "request_id": str(uuid.uuid4())},
                    staff_headers,
                )
                assert r.status_code == 200, r.content
                appt.refresh_from_db()
                assert appt.status == outcome
            if day == 13 and case == "cancelada":
                r = post(
                    staff,
                    f"/api/crm/prospects/{conv.prospect_id}/followup",
                    {"action": "resume"},
                    staff_headers,
                )
                assert r.status_code == 200, r.content
        maintain()
        if day in DUE:
            maintain()
            for attempt in FollowupAttempt.objects.filter(status="queued"):
                process(attempt.pk, model=model, transport=transport)
                process(attempt.pk, model=model, transport=transport)
                attempt.refresh_from_db()
                if attempt.status == "sent":
                    acknowledge(attempt.delivery)
    assert set(received).issubset({a["phone"] for a in actors})
    assert len({a["conv"].pk for a in actors}) == size
    for a in actors:
        case = a["case"]
        expected = DUE.copy()
        if case in {"realizada", "no_asistio", "reprogramada", "sin_permiso"}:
            expected = []
        elif case == "cancelada":
            expected = [14, 18, 22, 26, 28]
        elif case == "baja":
            expected = [1]
        elif case == "respuesta_al_vencer":
            expected.remove(5)
        sent = [(stamp, data) for stamp, data in received[a["phone"]] if data["type"] == "template"]
        days = [(stamp - START).days for stamp, _ in sent]
        crm = staff.get(f"/api/crm/prospects/{a['conv'].prospect_id}/followup").json()
        assert crm["cycle"]["closed_at"] and not crm["cycle"]["next_at"]
        if days != expected or days != [
            r["day"] for r in crm["attempts"] if r["status"] == "delivered"
        ]:
            faults.append((a["number"], case, "secuencia", days, expected))
        if case == "retoma" and any(
            "Guadalajara" not in json.dumps(data)
            for stamp, data in sent
            if (stamp - START).days > 12
        ):
            faults.append((a["number"], case, "zona obsoleta"))
        write(
            ledger,
            dict(
                event="result",
                number=a["number"],
                expected=expected,
                received=days,
                attempts=[(r["day"], r["status"], r["reason"]) for r in crm["attempts"]],
            ),
        )
    transport.close()
    write(ledger, dict(event="summary", size=size, faults=faults))
    assert not faults, faults
