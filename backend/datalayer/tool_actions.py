"""Transactional commercial actions requested by conversational tools."""

from django.db import transaction
from django.utils import timezone

from datalayer.models import Conversation, Prospect
from datalayer.prospects import prepare_contact, record_interest, record_name
from datalayer.public_inventory import (
    INVENTORY_REGIONS,
    lookup_public_title,
    read_public_offer,
    search_inventory,
)
from datalayer.schemas import PropertyLookup, SearchCriteria, SearchRequest


def apply_tool(conversation_id, revision, name, arguments, *, execution_id=None):
    from datalayer.turns import require_active_turn

    with transaction.atomic():
        conversation = Conversation.objects.select_for_update().get(pk=conversation_id)
        require_active_turn(conversation, revision, execution_id)
        if name == "stop_followup":
            from datalayer.followups import set_permission

            set_permission(conversation, False)
            return {
                "stopped": True,
                "detail": "No se enviarán más seguimientos. La persona puede seguir escribiendo.",
            }
        if name == "record_name":
            return record_name(conversation, arguments)
        if name == "record_interest":
            return record_interest(conversation, arguments)
        if name == "prepare_contact":
            return prepare_contact(conversation, arguments)
        if name == "find_property_by_title":
            lookup = PropertyLookup.model_validate(arguments)
            return lookup_public_title(**lookup.model_dump())
        if name == "search_properties":
            query = SearchRequest.model_validate(arguments)
            criteria = SearchCriteria.model_validate(
                {**conversation.criteria, **query.criteria_patch.model_dump(exclude_unset=True)}
            )
            region = conversation.location_region
            within_region = (
                region if region in INVENTORY_REGIONS and not (criteria.municipality or criteria.state)
                else None
            )
            result = search_inventory(criteria, query.offset, within_region=within_region)
            if within_region:
                result["location_region"] = within_region
            conversation.criteria = criteria.model_dump(mode="json")
            conversation.save(update_fields=["criteria", "updated_at"])
            from datalayer.followups import mark_intent

            if query.criteria_patch.model_dump(exclude_unset=True):
                mark_intent(conversation)
            Prospect.objects.filter(
                pk=conversation.prospect_id, criteria_source=conversation
            ).update(criteria=conversation.criteria, updated_at=timezone.now())
            return result
        if name == "get_property":
            if (
                not {"property_id"} <= set(arguments) <= {"property_id", "show_card", "show_again"}
                or type(arguments["property_id"]) is not int
                or type(arguments.get("show_card", True)) is not bool
                or type(arguments.get("show_again", False)) is not bool
            ):
                return {"error": "invalid_arguments"}
            prop = read_public_offer(arguments["property_id"])
            if not prop:
                return {"error": "property_not_available"}
            if not arguments.get("show_card", True):
                return {
                    "details": prop,
                    "presentation": "Responde exclusivamente al dato preguntado, en una frase breve. Para comparar, menciona solo las diferencias solicitadas. Los demás campos son contexto y no se enumeran. Un dato de inventario no se vuelve desconocido por ser una propiedad de prueba; indica esa condición brevemente sin inventar incertidumbre sobre su precio.",
                }
            return {"property": prop}
        return {"error": "unknown_tool"}
