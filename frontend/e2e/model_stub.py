"""Synthetic Anthropic and Google Calendar endpoints for the browser lab."""

import json
import re
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Lock
from time import time_ns
from urllib.parse import urlsplit

EVENTS_PATH = "/calendar/v3/calendars/primary/events"
CHANGES_CALENDAR = "Bearer calendar-e2e-changes"
CHANGES_SUMMARY = "Maia · Casa E2E cambios de visita"


class Providers(BaseHTTPRequestHandler):
    events = {}
    creates = []
    accepted_ms = {}
    lookups = []
    changes = []
    lost_responses = set()
    lock = Lock()
    followup_drafts = []
    whatsapp_receipts = []
    release_draft = Event()
    release_receipt = Event()
    release_create = Event()
    hold_create = ""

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
                        "accepted_ms": self.accepted_ms,
                        "events": list(self.events.values()),
                        "lookups": self.lookups,
                        "changes": self.changes,
                    }
                )
        elif self.path == "/audit/followup":
            if self.client_address[0] != "127.0.0.1":
                self.send_error(403)
                return
            with self.lock:
                self.respond({"drafts": self.followup_drafts, "receipts": self.whatsapp_receipts})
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
            and self.headers.get("Authorization") not in {"Bearer calendar-e2e-token", CHANGES_CALENDAR}
        ):
            self.send_error(401)
            return
        if path == "/v1/messages":
            if data.get("tool_choice", {}).get("name") == "select_followup":
                context = json.loads(data["messages"][0]["content"])
                history = context["context"]["history"]
                paused = any("Preparar y pausar B1" in message["text"] for message in history)
                with self.lock:
                    self.followup_drafts.append("baja_primero" if paused else "aceptacion_primero")
                if paused and not self.release_draft.wait(35):
                    self.send_error(504)
                    return
            self.respond(model_reply(data))
        elif path == "/whatsapp/followup-e2e/messages":
            with self.lock:
                receipt = f"wamid.e2e-{len(self.whatsapp_receipts) + 1}"
                self.whatsapp_receipts.append({
                    "id": receipt, "to": data["to"], "attempt": data["biz_opaque_callback_data"],
                })
            if not self.release_receipt.wait(30):
                self.send_error(504)
                return
            self.respond({"messages": [{"id": receipt}]})
        elif path in {"/audit/followup/release-draft", "/audit/followup/release-receipt"}:
            if self.client_address[0] != "127.0.0.1":
                self.send_error(403)
                return
            gate = self.release_draft if path.endswith("draft") else self.release_receipt
            gate.set()
            self.respond({"released": True})
        elif path == "/audit/calendar":
            if self.client_address[0] != "127.0.0.1":
                self.send_error(403)
                return
            with self.lock:
                if "lose" in data:
                    self.lost_responses.add(data["lose"])
                elif data.get("hold_create"):
                    type(self).hold_create = data["hold_create"]
                elif data.get("release_create"):
                    self.release_create.set()
                else:
                    event = self.events[data["id"]]
                    event.update(start=data["start"], end=data["end"], etag="e2e-edited-externally")
            self.respond({"ok": True})
        elif path == "/calendar/v3/freeBusy":
            busy = []
            if self.headers.get("Authorization") == CHANGES_CALENDAR:
                with self.lock:
                    busy = [
                        {key: event[key]["dateTime"] for key in ("start", "end")}
                        for event in self.events.values()
                        if event["summary"] == CHANGES_SUMMARY and event["status"] != "cancelled"
                        and datetime.fromisoformat(event["end"]["dateTime"]) > datetime.fromisoformat(data["timeMin"])
                        and datetime.fromisoformat(event["start"]["dateTime"]) < datetime.fromisoformat(data["timeMax"])
                    ]
            self.respond({"calendars": {"primary": {"busy": busy}}})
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
                if self.hold_create != "unknown":
                    self.events[event["id"]] = event
                    self.accepted_ms[event["id"]] = time_ns() // 1_000_000
            if self.hold_create and not self.release_create.wait(30):
                self.close_connection = True
                return
            if self.hold_create == "unknown":
                self.close_connection = True
                return
            if data["summary"] == "Maia · Casa E2E con respuesta perdida":
                self.close_connection = True
                return
            self.respond(event)
        else:
            self.send_error(404)

    def change_event(self):
        url = urlsplit(self.path)
        if self.headers.get("Authorization") != CHANGES_CALENDAR or url.query != "sendUpdates=none":
            self.send_error(400)
            return
        if not url.path.startswith(EVENTS_PATH + "/"):
            self.send_error(404)
            return
        event_id = url.path.removeprefix(EVENTS_PATH + "/")
        with self.lock:
            event = self.events.get(event_id)
            if not event or event["status"] == "cancelled":
                self.respond({}, 410)
                return
            if event["etag"] != self.headers.get("If-Match"):
                self.respond({}, 412)
                return
            if self.command == "PATCH":
                event.update(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            else:
                event["status"] = "cancelled"
            event["etag"] = f"e2e-change-{len(self.changes) + 1}"
            self.changes.append({"id": event_id, "method": self.command})
            if self.command in self.lost_responses:
                self.lost_responses.remove(self.command)
                self.close_connection = True
                return
            self.respond(event)

    do_PATCH = do_DELETE = change_event


def model_reply(request):
    messages = request["messages"]
    last = messages[-1]["content"]
    if request.get("system", "").startswith("Eres Maia y ayudas a escribir la descripción pública"):
        facts = json.loads(last)
        draft = facts.get("borrador")
        if draft:
            text = f"Un espacio para disfrutar: {draft.rstrip('.')}."
        elif bedrooms := facts.get("recámaras"):
            text = f"La propiedad cuenta con {bedrooms} {'recámara' if bedrooms == '1' else 'recámaras'}."
        else:
            name, value = next(iter(facts.items()))
            text = f"Un detalle de esta ficha: {name}, {value}."
        return {
            "id": "msg_e2e_description",
            "type": "message",
            "role": "assistant",
            "model": request["model"],
            "content": [{"type": "text", "text": text}],
            "stop_reason": "end_turn",
            "stop_sequence": None,
            "usage": {"input_tokens": 1, "output_tokens": 1},
        }
    text = json.dumps(last, ensure_ascii=False)
    if request.get("tool_choice", {}).get("name") == "select_followup":
        template = json.loads(last)["templates"][0]
        tool = ("select_followup", "toolu_e2e_followup", {"template_id": template["id"]})
    elif isinstance(last, list) and last and last[0]["type"] == "tool_result":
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
    elif "Solicito asesor B2" in text:
        tool = ("record_interest", "toolu_human", {"human_requested": True})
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
