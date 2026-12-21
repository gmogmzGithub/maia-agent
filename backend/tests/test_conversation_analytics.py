from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from botocore.exceptions import EndpointConnectionError
from django.db import transaction
from django.test import Client
from django.utils import timezone

from datalayer import conversation_archive
from datalayer.conversation_analytics import (
    expires_at,
    human_request,
    register_fact,
    summary,
    unexpired,
)
from datalayer.conversation_history import import_history
from datalayer.models import Advisor, Conversation, ConversationFact, Message, User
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
    monkeypatch.setattr(pipeline, "object_store", lambda: store)
    monkeypatch.setattr(conversation_archive, "object_store", lambda: store)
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
    assert ConversationFact.objects.get(pk="visit:verified").detail["question"] == question.pk
    assert "question" not in ConversationFact.objects.get(pk="visit:unrelated").detail
    client = Client()
    client.force_login(administrator)
    assert client.put(
        f"/api/crm/analytics/archive/{question.pk}/topics",
        {"topics": ["disponibilidad"]}, content_type="application/json",
    ).status_code == 200
    assert ConversationFact.objects.get(pk="visit:verified").detail["from_topics"] == ["disponibilidad"]
