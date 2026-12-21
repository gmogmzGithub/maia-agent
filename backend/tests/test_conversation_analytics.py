from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from botocore.exceptions import EndpointConnectionError
from django.db import transaction
from django.test import Client
from django.utils import timezone

from datalayer import conversation_archive
from datalayer.conversation_analytics import (
    human_request,
    register_fact,
)
from datalayer.conversation_history import import_history
from datalayer.conversation_metrics import summary
from datalayer.conversation_retention import expires_at, unexpired
from datalayer.models import Advisor, Conversation, ConversationFact, Message, User
from tests.test_appointments import setup as appointment_setup  # noqa: F401
from worker import conversation_analytics as pipeline


class ObjectStore:
    def __init__(self):
        self.objects = {}
        self.down = False

    def put_object(self, *, Bucket, Key, Body, ContentType):
        if self.down:
            raise EndpointConnectionError(endpoint_url="http://garage")
        self.objects[Bucket, Key] = Body

    def get_object(self, *, Bucket, Key):
        return {"Body": BytesIO(self.objects[Bucket, Key])}

    def delete_object(self, *, Bucket, Key):
        self.objects.pop((Bucket, Key), None)


@pytest.fixture
def storage(settings, monkeypatch):
    settings.CONVERSATION_ARCHIVE_BUCKET = "analytics-test"
    settings.CONVERSATION_RETENTION_ENABLED = True
    store = ObjectStore()
    monkeypatch.setattr(conversation_archive, "_object_store", lambda: store)
    return store


def user(email, role):
    return User.objects.create_user(email, is_staff=True, crm_role=role)


def test_transactional_archive_retry_and_repeated_import(storage):
    conversation = Conversation.objects.create()
    with pytest.raises(RuntimeError), transaction.atomic():
        Message.objects.create(conversation=conversation, role="user", text="¿Precio?")
        raise RuntimeError
    assert not ConversationFact.objects.exists()
    message = Message.objects.create(
        conversation=conversation, role="user", text="¿Precio y puedo agendar una visita?"
    )
    storage.down = True
    pipeline.maintain()
    assert not storage.objects
    assert summary()["archive_pending_since"]
    assert summary()["pending_since"] is None
    storage.down = False
    pipeline.maintain()
    pipeline.maintain()
    assert len(storage.objects) == 1
    assert ConversationFact.objects.get(message_id=message.id).topics == ["visita", "precio"]
    assert {row["metric"]: row["count"] for row in summary()["metrics"]} == {
        "consulta": 1, "tema:visita": 1, "tema:precio": 1,
    }


def test_admin_archive_and_advisor_scope(storage):
    administrator, staff = user("admin@example.test", "admin"), user("staff@example.test", "advisor")
    advisor = Advisor.objects.create(user=staff, name="Asesora")
    conversation = Conversation.objects.create(advisor=advisor)
    visible = Message.objects.create(conversation=conversation, role="user", text="¿Precio?")
    Message.objects.create(conversation=Conversation.objects.create(), role="user", text="¿Visita?")
    pipeline.maintain()

    client = Client()
    client.force_login(staff)
    assert client.get(f"/api/crm/analytics/archive/{visible.pk}").status_code == 403
    own = client.get("/api/crm/analytics/metrics").json()["metrics"]
    assert {item["metric"] for item in own} == {"consulta", "tema:precio"}
    assert client.get(f"/api/crm/conversations/{conversation.pk}").json()["messages"][0]["text"] == "¿Precio?"
    conversation.advisor = None
    conversation.save(update_fields=["advisor"])
    assert client.get(f"/api/crm/conversations/{conversation.pk}").status_code == 403

    client.force_login(administrator)
    assert client.get(f"/api/crm/analytics/archive/{visible.pk}").json()["text"] == "¿Precio?"
    assert client.put(
        f"/api/crm/analytics/archive/{visible.pk}/topics",
        {"topics": ["disponibilidad"]}, content_type="application/json",
    ).status_code == 200
    pipeline.maintain()
    assert ConversationFact.objects.get(message_id=visible.id).topics == ["disponibilidad"]
    assert "tema:precio" not in {row["metric"] for row in summary()["metrics"]}


def test_expiration_retains_aggregate_and_scrubs_restored_text(storage):
    base = timezone.now()
    conversation = Conversation.objects.create()
    old = Message.objects.create(
        conversation=conversation, role="user", text="¿Hay visitas?",
        created_at=base - timedelta(days=370),
    )
    new = Message.objects.create(conversation=conversation, role="user", text="¿Cuál es el precio?")
    assert list(unexpired(conversation.messages)) == [new]
    import_history(100)
    pipeline.maintain()
    pipeline.maintain()
    old.refresh_from_db()
    assert old.text == ""
    assert ConversationFact.objects.filter(message_id=old.id).count() == 0
    assert len(storage.objects) == 1
    assert sum(row["count"] for row in summary()["metrics"] if row["metric"] == "consulta") == 2


def test_wait_uses_first_pending_message_and_assignment_segments(storage):
    now = timezone.now()
    conversation = Conversation.objects.create(human_requested_at=now)
    Message.objects.create(
        conversation=conversation, role="user", text="¿Hay visita?", created_at=now,
    )
    Message.objects.create(
        conversation=conversation, role="user", text="¿A qué precio?",
        created_at=now + timedelta(seconds=30),
    )
    human_request(conversation)
    for value, seconds in [(10, 60), (20, 90)]:
        register_fact(
            f"assign:{value}", "asignacion", now + timedelta(seconds=seconds),
            conversation=conversation, detail={"responsible": value},
        )
    Message.objects.create(
        conversation=conversation, role="assistant", kind="advisor_reply",
        text="El precio es de cinco millones.", created_at=now + timedelta(seconds=120),
    )
    pipeline.maintain()
    rows = {(row["metric"], row["advisor_id"]): row["total_seconds"] for row in summary()["metrics"]}
    assert rows["espera_respuesta", None] == 120
    assert rows["espera_humana", None] == 120
    assert rows["espera_sin_asignar", None] == 60
    assert rows["espera_asesor", 10] == rows["espera_asesor", 20] == 30


def test_leap_day_at_message_expiry():
    feb29 = datetime(2024, 2, 29, 14, tzinfo=UTC)
    assert expires_at(feb29) == datetime(2025, 2, 28, 14, tzinfo=UTC)
    conversation = Conversation.objects.create()
    expired = Message.objects.create(conversation=conversation, role="user", created_at=feb29)
    current = Message.objects.create(
        conversation=conversation, role="user", created_at=feb29 + timedelta(seconds=1),
    )
    assert expired not in unexpired(conversation.messages, expires_at(feb29))
    assert current in unexpired(conversation.messages, expires_at(feb29))


def test_verified_continuation_connects_outcomes_and_topic_corrections(storage):
    administrator = user("admin-outcomes@example.test", "admin")
    web = Conversation.objects.create()
    whatsapp = Conversation.objects.create(channel="whatsapp", context_origin=web)
    unrelated = Conversation.objects.create(channel="whatsapp")
    question = Message.objects.create(conversation=web, role="user", text="¿Puedo agendar una visita?")
    later = timezone.now() + timedelta(seconds=1)
    register_fact(
        "visit:verified", "visita_solicitada", later,
        conversation=whatsapp, detail={"appointment": "verified"},
    )
    register_fact(
        "visit:unrelated", "visita_solicitada", later,
        conversation=unrelated, detail={"appointment": "unrelated"},
    )
    pipeline.maintain()
    counts = {row["metric"]: row["count"] for row in summary()["metrics"] if row["channel"] == "whatsapp"}
    assert counts["visita_solicitada"] == 2
    assert counts["resultado:visita:visita_solicitada"] == 1
    client = Client()
    client.force_login(administrator)
    assert client.put(
        f"/api/crm/analytics/archive/{question.pk}/topics",
        {"topics": ["disponibilidad"]}, content_type="application/json",
    ).status_code == 200
    counts = {row["metric"]: row["count"] for row in summary()["metrics"] if row["channel"] == "whatsapp"}
    assert counts["resultado:disponibilidad:visita_solicitada"] == 1
    assert "resultado:visita:visita_solicitada" not in counts


def test_projection_reconciles_late_history_delivery_and_correction(storage):
    from datalayer.conversation_projection import project_pending
    from datalayer.models import WhatsAppDelivery

    administrator = user("admin-late@example.test", "admin")
    web = Conversation.objects.create()
    whatsapp = Conversation.objects.create(channel="whatsapp", context_origin=web)
    now = timezone.now() - timedelta(minutes=5)
    question = Message.objects.create(
        conversation=web, role="user", text="¿Puedo visitar?", created_at=now,
    )
    reply = Message.objects.create(
        conversation=whatsapp, role="assistant", text="Podemos agendar una visita.",
        created_at=now + timedelta(seconds=10),
    )
    delivery = WhatsAppDelivery.objects.create(
        conversation=whatsapp, message=reply, event_key="analytics:delivery", status="queued",
    )
    register_fact(
        "visita:historial", "visita_solicitada", now + timedelta(seconds=60),
        conversation=whatsapp, detail={"appointment": "history"},
    )
    pipeline.maintain()
    assert not any(row["metric"] == "espera_respuesta" for row in summary()["metrics"])

    client = Client()
    client.force_login(administrator)
    assert client.put(
        f"/api/crm/analytics/archive/{question.pk}/topics",
        {"topics": ["precio"]}, content_type="application/json",
    ).status_code == 200
    delivery.status = "sent"
    delivery.sent_at = now + timedelta(seconds=45)
    delivery.save(update_fields=["status", "sent_at"])
    pipeline.maintain()

    Message.objects.create(
        conversation=web, role="user", text="¿Sigue libre?", created_at=now - timedelta(seconds=15),
    )
    while project_pending(batch=1):
        pass
    pipeline.maintain()
    metrics = {row["metric"]: row for row in summary()["metrics"]}
    assert metrics["espera_respuesta"]["count"] == 1
    assert metrics["espera_respuesta"]["total_seconds"] == 60
    assert metrics["resultado:precio:visita_solicitada"]["count"] == 1
    assert metrics["respuesta:precio:pendiente"]["count"] == 1


def test_expiry_blocks_crm_and_archive_before_a_failed_delete_and_restores(storage, monkeypatch):
    from django.core.management import call_command

    timestamp = datetime(2024, 2, 29, 14, tzinfo=UTC)
    expires = expires_at(timestamp)
    monkeypatch.setattr(timezone, "now", lambda: expires - timedelta(seconds=1))
    administrator = user("retention-admin@example.test", "admin")
    conversation = Conversation.objects.create()
    message = Message.objects.create(
        conversation=conversation, role="user", text="¿Qué precio tiene?", created_at=timestamp,
    )
    pipeline.maintain()
    client = Client()
    client.force_login(administrator)
    url = f"/api/crm/analytics/archive/{message.pk}"
    assert client.get(url).status_code == 200
    monkeypatch.setattr(timezone, "now", lambda: expires)
    assert client.get(url).status_code == 404
    assert client.get(f"/api/crm/conversations/{conversation.pk}").json()["messages"] == []

    real_delete = storage.delete_object

    def interrupted(**kwargs):
        real_delete(**kwargs)
        raise EndpointConnectionError(endpoint_url="http://garage")

    with monkeypatch.context() as scope:
        scope.setattr(storage, "delete_object", interrupted)
        pipeline.maintain()
    assert not storage.objects
    assert ConversationFact.objects.filter(message_id=message.pk).exists()
    before = summary()["metrics"]
    call_command("apply_conversation_retention")
    call_command("apply_conversation_retention")
    assert summary()["metrics"] == before
    message.refresh_from_db()
    assert not message.text


@pytest.mark.django_db(transaction=True)
def test_summary_observes_one_snapshot_while_a_fact_is_compacted(storage):
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connection, connections

    from datalayer.conversation_projection import project_pending
    from datalayer.conversation_retention import expire_pending

    message = Message.objects.create(
        conversation=Conversation.objects.create(), role="user", text="¿Cuánto cuesta?",
        created_at=timezone.now() - timedelta(days=370),
    )
    project_pending()
    before = summary()["metrics"]
    assert before

    def compact():
        try:
            return expire_pending()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as executor:
        compacted = []

        def after_aggregate_read(execute, sql, params, many, context):
            result = execute(sql, params, many, context)
            if "core_conversationmetric" in sql and not compacted:
                compacted.append(executor.submit(compact).result(timeout=5))
            return result

        with connection.execute_wrapper(after_aggregate_read):
            during = summary()["metrics"]
    assert compacted == [1]
    assert not ConversationFact.objects.filter(message_id=message.pk).exists()
    assert during == before == summary()["metrics"]


def test_projection_resumes_after_classification_commits(storage, monkeypatch):
    from datalayer import conversation_projection

    conversation = Conversation.objects.create()
    question = Message.objects.create(conversation=conversation, role="user", text="¿Puedo visitarla?")
    register_fact(
        "visita:reintento", "visita_solicitada", timezone.now(),
        conversation=conversation, detail={"appointment": "retry"},
    )
    with monkeypatch.context() as scope:
        def interrupted(_facts):
            raise RuntimeError("worker interrumpido")

        scope.setattr(conversation_projection, "_link_outcomes", interrupted)
        with pytest.raises(RuntimeError, match="worker interrumpido"):
            pipeline.maintain()

    assert ConversationFact.objects.get(message_id=question.pk).classified_at
    assert summary()["pending_since"] is not None
    pipeline.maintain()
    pipeline.maintain()
    assert summary()["pending_since"] is None
    results = [row for row in summary()["metrics"] if row["metric"] == "resultado:visita:visita_solicitada"]
    assert len(results) == 1 and results[0]["count"] == 1


def test_late_receipt_replaces_wait_previously_attributed_to_web(storage):
    from datalayer.models import WhatsAppDelivery

    web = Conversation.objects.create()
    whatsapp = Conversation.objects.create(channel="whatsapp", context_origin=web)
    now = timezone.now() - timedelta(minutes=5)
    Message.objects.create(conversation=web, role="user", text="¿Está libre?", created_at=now)
    outgoing = Message.objects.create(
        conversation=whatsapp, role="assistant", text="Sigue libre.",
        created_at=now + timedelta(seconds=5),
    )
    delivery = WhatsAppDelivery.objects.create(
        conversation=whatsapp, message=outgoing, event_key="analytics:late-receipt", status="queued",
    )
    reply = Message.objects.create(
        conversation=web, role="assistant", text="Sigue libre.",
        created_at=now + timedelta(seconds=60),
    )
    pipeline.maintain()
    before = [item for item in summary()["metrics"] if item["metric"] == "espera_respuesta"]
    assert [(item["count"], item["total_seconds"]) for item in before] == [(1, 60)]

    # The prior version recorded the same wait key without a source reference.
    ConversationFact.objects.filter(pk=f"espera_respuesta:{reply.pk}:").update(detail={"seconds": 60})
    delivery.status = "sent"
    delivery.sent_at = now + timedelta(seconds=30)
    delivery.save(update_fields=["status", "sent_at"])
    pipeline.maintain()
    pipeline.maintain()
    after = [item for item in summary()["metrics"] if item["metric"] == "espera_respuesta"]
    assert [(item["count"], item["total_seconds"]) for item in after] == [(1, 30)]


def test_archive_lists_verified_thread_with_pagination_and_checks_permissions(storage):
    from uuid import uuid4

    admin = user("archive-list@example.test", "admin")
    advisor_user = user("archive-denied@example.test", "advisor")
    pending_user = user("archive-unassigned@example.test", "advisor")
    Advisor.objects.create(user=advisor_user, name="Asesora")
    web = Conversation.objects.create()
    whatsapp = Conversation.objects.create(channel="whatsapp", context_origin=web)
    question = Message.objects.create(conversation=web, role="user", text="¿Precio?")
    reply = Message.objects.create(conversation=web, role="assistant", text="Tres millones.")
    followup = Message.objects.create(conversation=whatsapp, role="user", text="¿Puedo visitarla?")
    Message.objects.create(conversation=Conversation.objects.create(), role="user", text="Otra consulta")
    pipeline.maintain()

    client = Client()
    client.force_login(advisor_user)
    assert client.get("/api/crm/analytics/archive").status_code == 403
    client.force_login(pending_user)
    assert client.get("/api/crm/analytics/metrics").status_code == 403
    client.force_login(admin)
    assert client.get("/api/crm/analytics/metrics").status_code == 200
    page = client.get("/api/crm/analytics/archive", {"conversation_id": web.pk}).json()
    assert [row["id"] for row in page["messages"]] == [followup.pk, reply.pk, question.pk]
    older = client.get(
        "/api/crm/analytics/archive", {"conversation_id": whatsapp.pk, "before": reply.pk}
    ).json()
    assert [row["id"] for row in older["messages"]] == [question.pk]
    assert client.get("/api/crm/analytics/archive", {"conversation_id": uuid4()}).json()["messages"] == []

    def correct(pk, topics):
        return client.put(
            f"/api/crm/analytics/archive/{pk}/topics", {"topics": topics}, content_type="application/json"
        )

    assert correct(question.pk, ["inexistente"]).status_code == 422
    assert correct(reply.pk, ["precio"]).status_code == 422
    assert correct(reply.pk + 1000, ["precio"]).status_code == 404


@pytest.mark.parametrize(("read_fails", "expires_during_read", "status"), [
    (False, True, 404),
    (True, True, 404),
    (True, False, 503),
])
def test_archive_revalidates_expiration_after_storage_read(
    storage, monkeypatch, read_fails, expires_during_read, status
):
    stamp = datetime(2024, 2, 29, 9, tzinfo=UTC)
    expiration = expires_at(stamp)
    monkeypatch.setattr(timezone, "now", lambda: expiration - timedelta(seconds=1))
    admin = user("archive-race@example.test", "admin")
    message = Message.objects.create(
        conversation=Conversation.objects.create(), role="user", text="¿Precio?", created_at=stamp,
    )
    pipeline.maintain()
    read = storage.get_object

    def storage_read(**kwargs):
        if expires_during_read:
            monkeypatch.setattr(timezone, "now", lambda: expiration)
        if read_fails:
            raise EndpointConnectionError(endpoint_url="http://garage")
        return read(**kwargs)

    monkeypatch.setattr(storage, "get_object", storage_read)
    client = Client()
    client.force_login(admin)
    assert client.get(f"/api/crm/analytics/archive/{message.pk}").status_code == status
    if expires_during_read:
        fact = ConversationFact.objects.get(message_id=message.pk)
        assert conversation_archive.read_archived(fact) is None


def test_retention_deletes_every_object_version_but_only_for_the_expired_message(storage, settings, monkeypatch):
    from datalayer.conversation_retention import expire_pending

    settings.CONVERSATION_ARCHIVE_VERSIONED = True
    conversation = Conversation.objects.create()
    stamp = timezone.now()
    old = Message.objects.create(conversation=conversation, role="user", text="¿Precio?", created_at=stamp)
    recent = Message.objects.create(
        conversation=conversation, role="user", text="¿Hay visita?", created_at=stamp + timedelta(minutes=1),
    )
    pipeline.maintain()
    bucket = settings.CONVERSATION_ARCHIVE_BUCKET
    key = f"conversations/{conversation.pk}/{old.pk}.json"
    neighbor = key + ".copy"
    removed = []

    class Pages:
        def paginate(self, *, Bucket, Prefix):
            assert (Bucket, Prefix) == (bucket, key)
            yield {"Versions": [{"Key": key, "VersionId": "1"}, {"Key": neighbor, "VersionId": "2"}]}
            yield {"DeleteMarkers": [{"Key": key, "VersionId": "3"}]}

    def paginator(operation):
        assert operation == "list_object_versions"
        return Pages()

    def delete(*, Bucket, Key, VersionId=None):
        assert Bucket == bucket
        removed.append((Key, VersionId))
        if VersionId is None:
            storage.objects.pop((Bucket, Key))

    monkeypatch.setattr(storage, "get_paginator", paginator, raising=False)
    monkeypatch.setattr(storage, "delete_object", delete)
    assert expire_pending(now=expires_at(stamp)) == 1
    assert removed == [(key, None), (key, "1"), (key, "3")]
    assert (bucket, f"conversations/{conversation.pk}/{recent.pk}.json") in storage.objects


def test_archive_ignores_missing_messages_and_candidates_that_expire_before_lock(storage, monkeypatch):
    from datalayer.conversation_archive import archive_pending
    from datalayer.conversation_projection import project_pending

    stamp = timezone.now()
    conversation = Conversation.objects.create()
    Message.objects.create(conversation=conversation, role="user", text="Vence primero", created_at=stamp)
    missing = Message.objects.create(
        conversation=conversation, role="user", text="Borrado de origen", created_at=stamp + timedelta(minutes=1)
    )
    missing.delete()
    project_pending()

    monkeypatch.setattr(timezone, "now", lambda: expires_at(stamp) - timedelta(seconds=1))

    def storage_after_selection():
        monkeypatch.setattr(timezone, "now", lambda: expires_at(stamp))
        return storage

    monkeypatch.setattr(conversation_archive, "_object_store", storage_after_selection)
    archive_pending()
    assert not storage.objects
    assert not ConversationFact.objects.filter(archived_at__isnull=False).exists()


def test_retention_is_opt_in_and_restore_requires_storage(storage, settings):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    from datalayer.conversation_retention import expire_pending

    settings.CONVERSATION_RETENTION_ENABLED = False
    settings.CONVERSATION_ARCHIVE_BUCKET = ""
    pipeline.maintain()
    assert expire_pending() == 0
    with pytest.raises(CommandError, match="habilita la caducidad"):
        call_command("apply_conversation_retention")
    settings.CONVERSATION_RETENTION_ENABLED = True
    with pytest.raises(CommandError, match="Configura el bucket"):
        call_command("apply_conversation_retention")


def test_restore_projects_unprocessed_history_and_refuses_to_leave_expired_facts(storage):
    from django.core.management import call_command
    from django.core.management.base import CommandError

    stamp = timezone.now() - timedelta(days=400)
    advisor = Advisor.objects.create(name="Adscrita hoy")
    conversation = Conversation.objects.create(advisor=advisor)
    # Bulk insertion represents a transcript from before transactional fact ingestion.
    message = Message.objects.bulk_create([
        Message(conversation=conversation, role="user", text="¿Precio?", created_at=stamp),
    ])[0]
    register_fact("wait:expired", "espera_respuesta", stamp, detail={"seconds": 3610})
    call_command("apply_conversation_retention", verbosity=0)
    details = summary()["metrics"]
    count = next(row for row in details if row["metric"] == "consulta")
    wait = next(row for row in details if row["metric"] == "espera_respuesta")
    assert count["advisor_id"] is None
    assert wait["duration_bands"] == {"1 h o más": 1}
    assert not Message.objects.get(pk=message.pk).text
    assert not ConversationFact.objects.exists()
    assert not summary()["archive_pending_since"]

    # A damaged restore with a reference to a missing journey must fail closed.
    from uuid import uuid4

    orphan = register_fact("orphan:expired", "visita_solicitada", stamp)
    ConversationFact.objects.filter(pk=orphan.pk).update(
        conversation_id=uuid4(), classified_at=stamp, detail={"journey_projected": False}
    )
    with pytest.raises(CommandError, match="hechos de conversación vencidos"):
        call_command("apply_conversation_retention", verbosity=0)


def test_projection_ignores_failed_and_hidden_replies_before_attributing_a_clarification(storage):
    from datalayer.models import WhatsAppDelivery

    web = Conversation.objects.create()
    whatsapp = Conversation.objects.create(channel="whatsapp", context_origin=web)
    now = timezone.now()
    question = Message.objects.create(conversation=web, role="user", text="¿Puedo visitar?", created_at=now)
    Message.objects.create(
        conversation=web, role="assistant", display_kind="hidden", text="Acción interna",
        created_at=now + timedelta(seconds=2),
    )
    failed = Message.objects.create(
        conversation=whatsapp, role="assistant", text="Coordinemos la cita.",
        created_at=now + timedelta(seconds=4),
    )
    WhatsAppDelivery.objects.create(
        conversation=whatsapp, message=failed, status="failed", event_key="analytics:failed-reply",
    )
    pipeline.maintain()
    assert not any(row["metric"] == "espera_respuesta" for row in summary()["metrics"])

    Message.objects.create(
        conversation=web, role="assistant", text="¿Qué día prefieres para la visita?",
        created_at=now + timedelta(seconds=12),
    )
    pipeline.maintain()
    rows = {row["metric"]: row for row in summary()["metrics"]}
    assert rows["espera_respuesta"]["total_seconds"] == 12
    assert rows["respuesta:visita:aclaracion"]["count"] == 1

    admin = user("archive-clarification@example.test", "admin")
    client = Client()
    client.force_login(admin)
    result = client.put(
        f"/api/crm/analytics/archive/{question.pk}/topics",
        {"topics": ["disponibilidad"]}, content_type="application/json",
    )
    assert result.status_code == 200
    assert "respuesta:disponibilidad:pendiente" in {row["metric"] for row in summary()["metrics"]}


def test_history_import_projects_original_appointment_request_confirmation_and_cancellation(
    storage, appointment_setup  # noqa: F811
):
    from uuid import uuid4

    from datalayer.models import Appointment, AppointmentOperation

    conversation, offer, connection, start = appointment_setup
    message = Message.objects.create(conversation=conversation, role="user", text="¿Puedo agendar una visita?")
    visit = Appointment.objects.create(
        conversation=conversation, prospect=conversation.prospect, property=offer,
        advisor=connection.advisor, connection=connection, connection_generation=connection.generation,
        start=start, end=start + timedelta(hours=1),
    )
    for action, status in [
        ("create", "completed"), ("move", "completed"), ("cancel", "completed"),
        ("cancel", "failed"),
    ]:
        AppointmentOperation.objects.create(
            appointment=visit, request_id=uuid4(), action=action, status=status,
            start=visit.start, end=visit.end, google_id=visit.google_id,
        )
    import_history(500)
    pipeline.maintain()
    metrics = {row["metric"]: row["count"] for row in summary()["metrics"]}
    for outcome in ("visita_solicitada", "visita_confirmada", "visita_cancelada"):
        assert metrics[outcome] == metrics[f"resultado:visita:{outcome}"] == 1
    assert ConversationFact.objects.filter(detail__question=message.pk).count() == 3

    # Opening an offer is linked to the conversation without requiring an appointment.
    register_fact("offer:view", "ficha_abierta", timezone.now(), conversation=conversation)
    pipeline.maintain()
    assert any(
        row["metric"] == "resultado:visita:ficha_abierta" and row["count"] == 1
        for row in summary()["metrics"]
    )
