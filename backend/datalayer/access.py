"""Responsibility policy shared by CRM entry points and domain commands."""

from functools import cached_property

from django.core.exceptions import PermissionDenied
from django.db.models import Exists, F, OuterRef, Q

from datalayer.models import Advisor, Property


class Access:
    def __init__(self, actor):
        self.actor = actor

    @property
    def staff(self):
        actor = self.actor
        return bool(actor and actor.is_authenticated and actor.is_active and actor.is_staff)

    def administrator(self, *, legacy=True):
        return self.staff and (
            self.actor.is_superuser
            or self.actor.crm_role == "admin"
            or legacy
            and self.actor.crm_role == ""
        )

    @cached_property
    def advisor_id(self):
        return (
            Advisor.objects.filter(user=self.actor).values_list("pk", flat=True).first()
            if self.staff
            else None
        )

    def scope(self, rows, kind):
        if self.administrator():
            return rows
        key = self.advisor_id
        if not key:
            return rows.none()
        filters = {
            "capture": Q(advisor_id=key),
            "property": Q(advisor_id=key),
            "prospect": Q(advisor_id=key),
            "conversation": Q(prospect__advisor_id=key) | Q(prospect__isnull=True, advisor_id=key),
            "appointment": Q(advisor_id=key)
            | Q(property__advisor_id=key)
            | Q(prospect__advisor_id=key),
            "closing": Q(offer__advisor_id=key) | Q(offer__isnull=True, author=self.actor),
        }
        return rows.filter(filters[kind])

    def owns(self, record, kind):
        if self.administrator():
            return True
        return self.scope(type(record).objects.filter(pk=record.pk), kind).exists()

    def require_record(self, record, kind):
        if not self.owns(record, kind):
            raise PermissionDenied("Este expediente corresponde a otro asesor.")

    def require_notification(self, record):
        if self.owns(record.conversation, "conversation"):
            return
        from datalayer.models import Appointment

        appointment_id = record.payload.get("_appointment_id")
        if record.reason == "appointment" and appointment_id:
            appointment = Appointment.objects.filter(
                pk=appointment_id, conversation_id=record.conversation_id
            ).first()
            if appointment and self.owns(appointment, "appointment"):
                return
        raise PermissionDenied("Este aviso corresponde a otro asesor.")

    def require_assignment(self, assigned_id):
        if (
            not self.administrator()
            and assigned_id is not None
            and int(assigned_id) != self.advisor_id
        ):
            raise PermissionDenied("Solo el administrador puede reasignar expedientes.")

    def require_calendar(self, target_id):
        if not self.administrator() and int(target_id) != self.advisor_id:
            raise PermissionDenied("El calendario corresponde a otro asesor.")

    def require_appointment(self, conversation, prop, appointment=None):
        if self.administrator():
            return
        if appointment is not None and self.owns(appointment, "appointment"):
            return
        responsible = (
            conversation.prospect.advisor_id
            if conversation.prospect_id
            else conversation.advisor_id
        )
        if not self.advisor_id or self.advisor_id not in {prop.advisor_id, responsible}:
            raise PermissionDenied("La cita corresponde a otros asesores.")

    def require_property_creation(self, assigned_id):
        if not self.administrator() and (
            not self.advisor_id or int(assigned_id or 0) != self.advisor_id
        ):
            raise PermissionDenied("Asigna la propiedad a tu cuenta de asesor.")

    def require_closing_creation(self, offer_id, physical_property_id=None):
        if self.administrator():
            return
        from datalayer.models import Property

        if not offer_id or physical_property_id:
            raise PermissionDenied("La vinculación histórica requiere al administrador.")
        self.require_record(Property.objects.get(pk=offer_id), "property")

    def require_buyer(self, buyer_id, offer_id):
        from datalayer.models import Appointment, Prospect

        if (
            self.administrator()
            or self.scope(Prospect.objects.filter(pk=buyer_id), "prospect").exists()
        ):
            return
        if (
            self.advisor_id
            and offer_id
            and Appointment.objects.filter(
                property_id=offer_id, property__advisor_id=self.advisor_id, prospect_id=buyer_id
            ).exists()
        ):
            return
        raise PermissionDenied("El contacto no participa en este expediente.")

    def require_searches(self, prospect_id):
        from datalayer.models import ClosingRevision, Prospect

        if (
            self.administrator()
            or self.scope(Prospect.objects.filter(pk=prospect_id), "prospect").exists()
        ):
            return
        if (
            self.advisor_id
            and ClosingRevision.objects.filter(
                number=F("closing__revision"),
                closing__offer__advisor_id=self.advisor_id,
                closing__status="confirmed",
                buyer_id=prospect_id,
            ).exists()
        ):
            return
        raise PermissionDenied("La búsqueda corresponde a otro expediente.")

    def require_contacts(self, data, offer_id=None):
        values = data.get("data") or data
        if not isinstance(values, dict):
            raise PermissionDenied
        if values.get("buyer_id"):
            self.require_buyer(values["buyer_id"], offer_id)
        if data.get("intent_id"):
            from datalayer.models import SearchIntent

            self.require_record(SearchIntent.objects.get(pk=data["intent_id"]).prospect, "prospect")


def administrator(actor, *, legacy=True):
    return Access(actor).administrator(legacy=legacy)


def advisor_id(actor):
    return Access(actor).advisor_id


def scope(rows, actor, kind):
    return Access(actor).scope(rows, kind)


def require_record(actor, record, kind):
    Access(actor).require_record(record, kind)


def can_read_capture(actor, capture):
    return Access(actor).owns(capture, "capture")


def commercial_properties(actor):
    from datalayer.inventory import managed_inventory, managed_property

    access = Access(actor)
    inventory = managed_inventory()
    if not access.administrator():
        visible = access.scope(Property.objects.filter(pk=OuterRef("pk")), "property")
        inventory = inventory.annotate(can_view_private=Exists(visible))
    values = []
    for prop in inventory:
        value = managed_property(prop)
        if not getattr(prop, "can_view_private", True):
            value.update(
                private_data={},
                internal_notes="",
                source_current=None,
                capture_id=None,
                closing_id=None,
            )
        values.append(value)
    return values


def require_buyer(actor, buyer_id, offer_id):
    Access(actor).require_buyer(buyer_id, offer_id)
