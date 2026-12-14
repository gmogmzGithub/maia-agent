"""Synthetic Anthropic and Google Calendar endpoints for the browser lab."""

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import urlsplit

EVENTS_PATH = "/calendar/v3/calendars/primary/events"


class Providers(BaseHTTPRequestHandler):
    events = {}
    creates = []
    lookups = []
    lock = Lock()

    def respond(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/audit/calendar":
            if self.client_address[0] != "127.0.0.1":
                self.send_error(403)
                return
            with self.lock:
                self.respond(
                    {
                        "creates": self.creates,
                        "events": list(self.events.values()),
                        "lookups": self.lookups,
                    }
                )
        elif self.path.startswith(EVENTS_PATH + "/"):
            with self.lock:
                event_id = self.path.removeprefix(EVENTS_PATH + "/")
                event = self.events.get(event_id)
                self.lookups.append(event_id)
            self.respond(event or {}, 200 if event else 404)
        else:
            self.send_error(404)

    def do_POST(self):
        path = urlsplit(self.path).path
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if (
            path.startswith("/calendar/")
            and self.headers.get("Authorization") != "Bearer calendar-e2e-token"
        ):
            self.send_error(401)
            return
        if path == "/v1/messages":
            self.respond(model_reply(data))
        elif path == "/calendar/v3/freeBusy":
            self.respond({"calendars": {"primary": {"busy": []}}})
        elif path == EVENTS_PATH:
            if urlsplit(self.path).query != "sendUpdates=none":
                self.send_error(400)
                return
            with self.lock:
                self.creates.append({"id": data["id"], "summary": data["summary"]})
                if data["id"] in self.events:
                    self.respond({}, 409)
                    return
                event = {**data, "etag": "e2e-version-1", "status": "confirmed"}
                self.events[event["id"]] = event
            if data["summary"] == "Maia · Casa E2E con respuesta perdida":
                self.close_connection = True
                return
            self.respond(event)
        else:
            self.send_error(404)


def model_reply(request):
    messages = request["messages"]
    last = messages[-1]["content"]
    text = json.dumps(last, ensure_ascii=False)
    if isinstance(last, list) and last and last[0]["type"] == "tool_result":
        result = json.loads(last[0]["content"])
        call = last[0]["tool_use_id"]
        if call == "toolu_choose" and result.get("options"):
            prop = re.search(
                r"inmueble (\d+)", json.dumps(messages[-3]["content"], ensure_ascii=False)
            )
            tool = (
                "prepare_visit",
                "toolu_prepare",
                {
                    "action": "create",
                    "property_id": int(prop[1]),
                    "start": result["options"][0]["start"],
                },
            )
        elif call == "toolu_prepare" and result.get("proposal"):
            tool = final(
                "Revisa el horario de la visita.",
                {
                    "kind": "visit",
                    "proposal_id": result["proposal"]["id"],
                },
                "visit_confirmation",
            )
        else:
            tool = final(
                "Hay un horario disponible."
                if result.get("options")
                else "El asesor revisará tu solicitud."
            )
    elif match := re.search(
        r"(Consultar horarios para el|Me funciona el primer horario del) inmueble (\d+)", text
    ):
        choice = "primer horario" in match[1]
        tool = (
            "visit_slots",
            "toolu_choose" if choice else "toolu_options",
            {"property_id": int(match[2])},
        )
    elif "Consulta posterior a la reanudación" in text:
        tool = final("Retomamos la búsqueda.")
    else:
        tool = final(
            "Puedo ayudarte con esta propiedad.", {"kind": "contact"}, "contact_confirmation"
        )
    name, call_id, arguments = tool
    return {
        "id": "msg_e2e",
        "type": "message",
        "role": "assistant",
        "model": request["model"],
        "content": [{"type": "tool_use", "id": call_id, "name": name, "input": arguments}],
        "stop_reason": "tool_use",
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


def final(text, control=None, kind=None):
    blocks = [{"kind": "text", "text": text}]
    if control:
        blocks.append(control)
    return (
        "propose_reply",
        "toolu_e2e",
        {
            "blocks": blocks,
            "continuity": {
                "purpose": "Consultar una propiedad",
                "pending": {"kind": kind, "subject": "Acción solicitada"} if kind else None,
            },
        },
    )


ThreadingHTTPServer(("0.0.0.0", 8080), Providers).serve_forever()
