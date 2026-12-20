"""Single opt-in exercise. Use a disposable database and an authorized Calendar bridge."""

import json
import os
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

import pytest

from datalayer.appointments import slots
from datalayer.booking_tools import visit_tool
from datalayer.models import Appointment
from tests.test_appointments import setup as appointment_setup  # noqa: F401
from tests.test_increment import browser, post
from tests.test_prospects import staff_browser
from worker.appointments import process
from worker.google_calendar import CalendarError


class ConnectedCalendar:
    def __init__(self, command):
        self.command = command
        self.key = self.marker = ""

    def call(self, action, **kwargs):
        result = subprocess.run(
            self.command,
            input=json.dumps(dict(action=action, key=self.key, marker=self.marker, **kwargs)),
            capture_output=True,
            text=True,
            timeout=35,
            check=True,
        )
        data = json.loads(result.stdout)
        if "error" in data:
            raise CalendarError(data["error"], data["status"])
        return data["result"]

    def busy(self, start, end):
        return self.call("busy", start=start.isoformat(), end=end.isoformat())

    def create(self, body):
        assert body["id"] == self.key
        return self.call("create", body=body)

    def event(self, key):
        assert key == self.key
        return self.call("event")

    def change(self, key, body, etag):
        assert key == self.key
        return self.call("move", body=body, etag=etag)

    def delete(self, key, etag):
        assert key == self.key
        return self.call("delete", etag=etag)


@pytest.mark.django_db(transaction=True)
def test_connected_visit(request):
    if not os.environ.get("MAIA_CALENDAR_BRIDGE"):
        pytest.skip("Requiere un calendario autorizado")
    calendar = ConnectedCalendar(json.loads(os.environ["MAIA_CALENDAR_BRIDGE"]))
    conv, prop, _, _ = request.getfixturevalue("appointment_setup")
    staff, headers, _ = staff_browser()
    guest, csrf = browser()
    conv.browser_id = guest.session["browser_id"]
    conv.save()
    times = slots(conv, prop.pk, calendar=calendar)["options"]
    start = times[0]["start"]
    proposal = visit_tool(
        conv.pk,
        conv.revision,
        "prepare_visit",
        {"action": "create", "property_id": prop.pk, "start": start},
    )["proposal"]
    path = f"/api/conversations/{conv.pk}/visits/confirm"
    body = {"proposal_id": proposal["id"], "confirmed": True}
    record = {}
    for _ in range(2):
        assert post(guest, path, body, csrf).status_code == 200
    visit = Appointment.objects.get(conversation=conv)
    calendar.key, calendar.marker = visit.google_id, str(visit.pk)
    record.update(appointment=str(visit.pk), google_event=visit.google_id)
    try:
        process(visit.operations.get().pk, calendar)
        event = calendar.event(calendar.key)
        assert event["status"] == "confirmed" and not event.get("attendees")
        record["original"] = event["start"]["dateTime"]
        assert datetime.fromisoformat(record["original"]) == datetime.fromisoformat(start)
        times = slots(conv, prop.pk, calendar=calendar)["options"]
        for action in ("move", "cancel"):
            change = {"action": action, "request_id": str(uuid.uuid4()), "confirmed": True}
            if action == "move":
                change["start"] = times[0]["start"]
            r = post(staff, f"/api/crm/appointments/{visit.pk}/change", change, headers)
            assert r.status_code == 200, r.content
            process(visit.operations.get(request_id=change["request_id"]).pk, calendar)
            visit.refresh_from_db()
            if action == "move":
                record["moved"] = calendar.event(calendar.key)["start"]["dateTime"]
                assert (
                    datetime.fromisoformat(record["moved"])
                    == visit.start
                    != datetime.fromisoformat(start)
                )
            else:
                assert visit.status == "cancelled"
                assert (
                    guest.get(f"/api/conversations/{conv.pk}").json()["appointments"][0]["status"]
                    == "cancelled"
                )
                rows = staff.get("/api/crm/appointments").json()
                assert [r["status"] for r in rows if r["id"] == str(visit.pk)] == ["cancelled"]
                record["crm"] = visit.status
    finally:
        try:
            event = calendar.event(calendar.key)
            if event.get("status") != "cancelled":
                calendar.delete(calendar.key, event["etag"])
                event = calendar.event(calendar.key)
            record["google"] = event.get("status")
        except CalendarError as exc:
            if exc.status != 410:
                raise
            record["google"] = "cancelled"
        Path(os.environ["MAIA_PORTFOLIO_EVIDENCE"], "calendar.json").write_text(
            json.dumps(record, indent=2)
        )
    assert record["google"] == "cancelled"
