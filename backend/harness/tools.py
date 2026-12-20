"""Commercial tool dispatch and working results scoped to one turn."""

import re

from asgiref.sync import sync_to_async
from django.core.exceptions import ObjectDoesNotExist
from django.core.exceptions import ValidationError as DjangoValidationError
from pydantic import ValidationError

from datalayer.booking_tools import visit_tool
from datalayer.schemas import SearchCriteria, SearchRequest
from datalayer.tool_actions import apply_tool
from worker.google_calendar import CalendarError

FAREWELL = re.compile(
    r"(?:gracias[\s,.!¡]+)?"
    r"(?:\b(?:hasta luego|hasta pronto|adi[oó]s|luego vuelvo|luego regreso|"
    r"eso es todo(?: por hoy)?|ya con eso|por ahora (?:no quiero agendar|es todo))\b[\s,.!¡]*)+"
    r"(?:gracias(?: a ti| por tu ayuda)?)?",
    re.IGNORECASE,
)
VISIT_TOOLS = {"visit_slots", "prepare_visit", "request_visit_help"}
DIRECT_HANDOFF = re.compile(
    r"^\s*(?:(?:quiero|prefiero|necesito) hablar con|"
    r"(?:quiero|prefiero|necesito|me urge) que (?:me atienda|atienda mi consulta)|"
    r"prefiero que mi consulta la atienda)\s+"
    r"(?:una persona|alguien|un asesor|una asesora)\b",
    re.IGNORECASE,
)


class TurnTools:
    """Own search protections, available cards and recovery controls, not model retries."""

    def __init__(self, conversation_id, turn):
        self.turn = turn
        self.conversation_id = conversation_id
        self.revision = turn["revision"]
        self.initial_criteria = turn["criteria"]
        self.shown_ids = set(turn["shown_property_ids"])
        self.search_criteria = None
        self.cards = []
        self.recovery_control = None
        self.lookup_property_id = None
        self.property_references = {p["id"] for p in turn.get("referenced_properties", [])}
        latest = next((m["text"] for m in reversed(turn["messages"]) if m["role"] == "user"), "")
        self.closing = FAREWELL.fullmatch(latest.strip(" .,!¡")) is not None
        direct = DIRECT_HANDOFF.match(latest)
        self.direct_handoff = bool(direct and not re.search(
            r"\b(?:si|no (?:quiero que )?(?:registres|anotes|guardes))\b",
            latest[direct.end():].split(".", 1)[0], re.IGNORECASE
        ))

    async def execute(self, call):
        try:
            name = call["name"]
            arguments = call["input"]
            if self.closing and name in (VISIT_TOOLS | {"record_interest", "prepare_contact"}):
                result = {"error": "conversation_closing", "detail": "Despídete sin registrar interés ni proponer otra acción."}
            elif (
                self.turn.get("property_selection_needed") and name in {"visit_slots", "prepare_visit", "record_interest"}
                and not arguments.get("appointment_id")
            ):
                result = {"error": "property_selection_needed", "detail": "La opción indicada ya no se puede identificar como disponible. Pide que elija una ficha vigente antes de registrar interés o consultar horarios."}
            elif (
                self.lookup_property_id is not None and name in VISIT_TOOLS
                and (
                    not self.lookup_property_id
                    or ("property_id" in arguments and arguments["property_id"] != self.lookup_property_id)
                )
            ):
                result = {"error": "property_selection_needed", "detail": "Aclara qué ficha quiere visitar antes de continuar. No sustituyas la propiedad indicada."}
            elif (
                name in {"visit_slots", "prepare_visit"} and "property_id" in arguments
                and self.property_references and not arguments.get("appointment_id")
                and (
                    arguments["property_id"] not in self.property_references
                    or (len(self.property_references) > 1 and not self.lookup_property_id)
                )
            ):
                result = {"error": "property_selection_needed", "detail": "Usa la ficha mencionada por la persona en referenced_properties. Si hay varias, identifica una coincidencia antes de consultar horarios."}
            elif name == "search_properties":
                requested = SearchRequest.model_validate(call["input"])
                candidate = SearchCriteria.model_validate({
                    **(self.search_criteria or self.initial_criteria),
                    **requested.criteria_patch.model_dump(exclude_unset=True),
                }).model_dump(mode="json")
                if self.search_criteria is not None and candidate != self.search_criteria:
                    result = {"error": "ask_permission", "detail": "Propón el cambio de requisitos y espera otro mensaje del prospecto."}
                else:
                    result = await sync_to_async(apply_tool)(
                        self.conversation_id, self.revision, call["name"], call["input"],
                        execution_id=self.turn["execution_id"],
                    )
                    self.search_criteria = result["criteria"]
            elif name in VISIT_TOOLS:
                result = await sync_to_async(visit_tool)(
                    self.conversation_id, self.revision, call["name"], call["input"],
                    execution_id=self.turn["execution_id"],
                )
            else:
                result = await sync_to_async(apply_tool)(
                    self.conversation_id, self.revision, call["name"], call["input"],
                    execution_id=self.turn["execution_id"],
                )
        except CalendarError as exc:
            result = {"error": exc.code, "detail": "Google Calendar requiere revisión; no confirmes cita. Ofrece registrar la solicitud para el asesor."}
        except (ValidationError, DjangoValidationError, ValueError, TypeError, KeyError, ObjectDoesNotExist):
            result = {"error": "invalid_criteria", "detail": "Revisa los criterios y aclara la petición si es necesario."}
        matches = result.get("matches", [])
        if call["name"] == "find_property_by_title":
            self.lookup_property_id = matches[0]["id"] if len(matches) == 1 and not result["more_matches"] else 0
        # Track every imported fact read by the model, including show_card=False.
        observed = self.turn.setdefault("observed_public_sources", {})
        candidates = list(result.get("results", [])) + matches
        candidates.extend(result[k] for k in ("property", "details") if isinstance(result.get(k), dict))
        for prop in candidates:
            if prop.get("public_revision") is not None:
                observed[str(prop["id"])] = prop["public_revision"]
        if "results" in result:
            self.cards = [p for p in result["results"] if p["id"] not in self.shown_ids][:3]
        if "property" in result:
            prop = result["property"]
            if prop["id"] not in self.shown_ids or call["input"].get("show_again"):
                old = next((i for i, p in enumerate(self.cards) if p["id"] == prop["id"]), None)
                if old is None and len(self.cards) < 3:
                    self.cards.append(prop)
                elif old is not None:
                    prop["unconfirmed"] = [k for k in self.cards[old].get("unconfirmed", []) if prop.get(k) is None]
                    self.cards[old] = prop
            else:
                result["details"] = result.pop("property")
        result["presentation_property_ids"] = [p["id"] for p in self.cards]
        if name == "visit_slots" and result.get("options") and not call["input"].get("appointment_id"):
            self.turn.setdefault("visit_options", {})[int(call["input"]["property_id"])] = result["options"]
        if result.get("proposal"):
            proposal = result["proposal"]
            if proposal["action"] == "create":
                self.turn["offered_proposal"] = proposal
            self.recovery_control = {"kind": "visit", "proposal_id": str(result["proposal"]["id"])}
        elif result.get("pending_confirmation"):
            self.recovery_control = {"kind": "contact"}
        return result
