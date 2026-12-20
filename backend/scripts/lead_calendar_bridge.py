"""Run one calendar operation for a marked laboratory appointment using the connected service."""

import argparse
import json
import logging
import sys
from datetime import datetime

import django


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--advisor", required=True)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    django.setup()
    from datalayer.models import CalendarConnection
    from worker.google_calendar import CalendarError, GoogleCalendar

    data = json.load(sys.stdin)
    calendar = GoogleCalendar(
        CalendarConnection.objects.get(advisor__name=args.advisor, connected=True)
    )
    action, key, marker = data["action"], data["key"], data["marker"]
    try:
        if action == "busy":
            result = calendar.busy(
                datetime.fromisoformat(data["start"]), datetime.fromisoformat(data["end"])
            )
        else:
            if action in {"create", "move"}:
                body = data["body"]
                if (
                    body.get("attendees")
                    or "PRUEBA" not in body["summary"]
                    or body["extendedProperties"]["private"]["maia_appointment"] != marker
                ):
                    raise ValueError("Se requiere un evento de prueba sin invitados.")
            if action == "create":
                if body["id"] != key:
                    raise ValueError("El evento solicitado difiere de la cita de prueba.")
                result = calendar.create(body)
            else:
                event = calendar.event(key)
                if event.get("status") != "cancelled" and (
                    event.get("extendedProperties", {}).get("private", {}).get("maia_appointment")
                    != marker
                ):
                    raise ValueError("El evento no pertenece al ensayo.")
                if action == "event":
                    result = event
                elif action == "move":
                    result = calendar.change(key, body, data["etag"])
                elif action == "delete":
                    result = calendar.delete(key, data["etag"])
                else:
                    raise ValueError(action)
        print(json.dumps({"result": result}))
    except CalendarError as exc:
        print(json.dumps({"error": exc.code, "status": exc.status}))


if __name__ == "__main__":
    main()
