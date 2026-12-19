"""Exercise the domain and delivery seams, including failures between real steps."""

import json
import uuid
from datetime import timedelta

import httpx
import pytest
from django.db import connection, transaction
from django.test import Client
from django.utils import timezone
from procrastinate.contrib.django.models import ProcrastinateJob

from datalayer.capture_catalog import CONTRACT_VERSION
from datalayer.capture_work import capture_work
from datalayer.captures import accept, output, review
from datalayer.crm_attention import attention
from datalayer.deliveries import DeliveryAttempt, can_retry, incident, retry_capture_delivery
from datalayer.inventory import set_publication
from datalayer.models import Advisor, CaptureDelivery, Conversation, Notification
from datalayer.notifications import capture_event, conversation_notice
from datalayer.owner_notices import update
from datalayer.pending_work import pending_work
from tests.test_appointments import setup as setup  # noqa: F401
from tests.test_capture import approved
from tests.test_capture import owner as owner  # noqa: F401
from tests.test_external_whatsapp import signed_status
from tests.test_operational_work import advisor_account
from tests.test_owner_notices import configure
from worker.capture_delivery import deliver
from worker.tasks import maintain_captures
from worker.telegram import claim_notification, deliver_notification

pytestmark = pytest.mark.django_db(transaction=True)


def test_one_domain_event_selects_distinct_audiences_and_manual_publication_notifies_once(owner):
    capture, staff = approved(owner)
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    milestone = capture.events.get(action="accepted")
    before = capture.deliveries.count()
    capture_event(capture, milestone)
    assert capture.deliveries.count() == before
    team = capture.deliveries.get(channel="telegram", attachment__event_id=milestone.pk)
    assert team.attachment["audience"] == "team" and "/crm?capture=" in team.body
    owner_rows = capture.deliveries.filter(
        attachment__kind="owner_notice", subject="Recibimos tu aceptación de exclusividad"
    )
    assert set(owner_rows.values_list("channel", flat=True)) == {"email", "whatsapp"}
    assert all(
        row.attachment["audience"] == "owner" and "/propietarios?capture=" in row.body
        for row in owner_rows
    )
    set_publication(capture.property_id, True, actor=staff)
    set_publication(capture.property_id, True, actor=staff)
    assert (
        capture.deliveries.filter(
            channel="telegram", attachment__action="Propiedad publicada"
        ).count()
        == 1
    )
    capture.refresh_from_db()
    assert not incident(team)  # Its invitation to publish has expired.
    assert {row["audience"] for row in output(capture, staff=True)["deliveries"]} == {
        "team",
        "owner",
    }


def test_audience_fanout_rolls_back_with_its_domain_transaction(owner):
    capture, _ = approved(owner)
    before = capture.deliveries.count()
    with pytest.raises(RuntimeError), transaction.atomic():
        accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
        raise RuntimeError("abort after all audiences are prepared")
    capture.refresh_from_db()
    assert capture.status == "approved" and capture.deliveries.count() == before


@pytest.mark.parametrize(
    "status", ["failed", "blocked", "uncertain", "bounced", "complained", "suppressed"]
)
def test_newer_success_never_hides_an_independent_owner_notice_failure(owner, status):
    capture, _ = approved(owner)
    first = update(capture, "change:first", "Cambio uno", "Hechos públicos")[0]
    first.status = status
    first.save()
    second = update(capture, "change:second", "Cambio dos", "Otro hecho público")[0]
    second.status = "delivered"
    second.save()
    result = capture_work(capture)
    task = next(action for action in result["actions"] if action["action"] == "notification")
    assert f"Aviso {first.pk}, email: {status}" in task["reason"]
    assert "review" in result["tabs"]
    assert (
        not can_retry(first)
        if status in {"uncertain", "bounced", "complained", "suppressed"}
        else can_retry(first)
    )


def test_interrupted_sends_are_recovered_and_never_replayed(owner, settings, monkeypatch):
    capture, staff = approved(owner)
    conversation = Conversation.objects.create(browser_id=uuid.uuid4(), advisor=capture.advisor)
    notice = conversation_notice(conversation, "human_request", "test:interruption")
    settings.TELEGRAM_BOT_TOKEN = "test"
    capture.advisor.telegram_chat_id = "12345"
    capture.advisor.save()
    assert claim_notification(notice.pk)
    receipt = capture.deliveries.get(channel="email", attachment__kind="capture_contract")
    with transaction.atomic():
        receipt = CaptureDelivery.objects.select_for_update().get(pk=receipt.pk)
        DeliveryAttempt(receipt).start()
    old = timezone.now() - timedelta(minutes=11)
    Notification.objects.filter(pk=notice.pk).update(updated_at=old)
    CaptureDelivery.objects.filter(pk=receipt.pk).update(updated_at=old)
    assert DeliveryAttempt.recover_interrupted() == 2
    assert DeliveryAttempt.recover_interrupted() == 0
    monkeypatch.setattr(
        "worker.telegram.send", lambda *a, **k: pytest.fail("uncertain send replayed")
    )
    deliver_notification(notice.pk)
    notice.refresh_from_db()
    receipt.refresh_from_db()
    assert notice.status == receipt.status == "uncertain"
    assert not can_retry(notice) and not can_retry(receipt)
    assert any(t["action"] == "team_notification" for t in pending_work(staff))
    client = Client()
    client.force_login(staff)
    assert (
        client.post(
            f"/api/crm/notifications/{notice.pk}/retry", data="{}", content_type="application/json"
        ).status_code
        == 409
    )


def test_recent_sends_and_confirmed_receipts_survive_recovery(owner):
    capture, _ = approved(owner)
    row = capture.deliveries.get(channel="email", attachment__kind="capture_contract")
    with transaction.atomic():
        row = CaptureDelivery.objects.select_for_update().get(pk=row.pk)
        attempt = DeliveryAttempt(row)
        attempt.start()
    assert DeliveryAttempt.recover_interrupted() == 0
    CaptureDelivery.objects.filter(pk=row.pk).update(
        status="delivered", provider_id="callback-first"
    )
    assert attempt.finish("sent", provider_id="late-http-result") == 0
    row.refresh_from_db()
    assert (row.status, row.provider_id) == ("delivered", "callback-first")


def test_recovery_leaves_an_authorized_retry_in_progress_with_its_live_worker(owner):
    capture, _ = approved(owner)
    row = capture.deliveries.get(channel="email", attachment__kind="capture_contract")
    jobs = ProcrastinateJob.objects.filter(task_name="deliver_capture_message", args={"delivery_id": row.pk})
    previous_job = jobs.get().pk
    with transaction.atomic():
        # The previous worker exited after persisting a rejection but before finishing its job.
        row = CaptureDelivery.objects.select_for_update().get(pk=row.pk)
        row.status = "failed"
        row.save(update_fields=["status"])
        retry_capture_delivery(row)
        retry_job = jobs.exclude(pk=previous_job).get().pk
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id")
            live_worker = cursor.fetchone()[0]
            cursor.execute("UPDATE procrastinate_jobs SET status = 'doing' WHERE id = %s", [previous_job])
            cursor.execute(
                "UPDATE procrastinate_jobs SET status = 'doing', worker_id = %s WHERE id = %s",
                [live_worker, retry_job],
            )
        attempt = DeliveryAttempt(row)
        attempt.start()

        maintain_captures(0)

        row.refresh_from_db()
        assert row.status == "sending"
        assert attempt.finish("sent", provider_id="known-receipt") == 1
        with connection.cursor() as cursor:
            cursor.execute("UPDATE procrastinate_jobs SET status = 'succeeded' WHERE id = %s", [retry_job])
        maintain_captures(0)
        row.refresh_from_db()
        assert (row.status, row.provider_id) == ("sent", "known-receipt")
        assert ProcrastinateJob.objects.get(pk=previous_job).status == "todo"
        transaction.set_rollback(True)


def test_unsent_capture_alert_follows_current_advisor(owner, settings):
    capture, _ = approved(owner)
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    row = capture.deliveries.get(channel="telegram", attachment__action="Exclusividad aceptada")
    new_advisor = Advisor.objects.create(name="Nuevo responsable", telegram_chat_id="98765")
    capture.advisor = new_advisor
    capture.save()
    settings.TELEGRAM_BOT_TOKEN = "test"
    sent = []

    def transport(request):
        assert not connection.in_atomic_block
        if request.url.path.endswith("getChat"):
            return httpx.Response(
                200, json={"ok": True, "result": {"id": 98765, "type": "private"}}
            )
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        deliver(row.pk, client=client)
        deliver(row.pk, client=client)
    row.refresh_from_db()
    assert row.recipient == "98765" and row.status == "sent" and row.attempts == 1
    assert len(sent) == 1 and sent[0]["chat_id"] == "98765"


def test_publication_deliveries_keep_recipient_permissions_and_independent_channel_states(owner, settings):
    configure(settings)
    settings.WHATSAPP_OWNER_PUBLISHED_TEMPLATE = settings.WHATSAPP_OWNER_APPROVAL_TEMPLATE
    settings.WHATSAPP_BUSINESS_ACCOUNT_ID = "test-business-account"
    settings.META_APP_SECRET = "synthetic-callback-key"
    settings.TELEGRAM_BOT_TOKEN = "synthetic-telegram-token"
    capture, staff = approved(owner)
    _, old_advisor, old_session = advisor_account(capture.advisor)
    old_advisor.telegram_chat_id = "12345"
    old_advisor.save()
    _, current_advisor, current_session = advisor_account(email="replacement-c4@example.test")
    current_advisor.telegram_chat_id = "98765"
    current_advisor.save()
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    capture = review(capture.pk, staff, {"action": "publish", "revision": capture.revision})
    telegram = capture.deliveries.get(channel="telegram", attachment__action="Propiedad publicada")
    email = capture.deliveries.get(channel="email", attachment__notice="published")
    whatsapp = capture.deliveries.get(channel="whatsapp", attachment__notice="published")
    assert telegram.recipient == "12345"
    staff_session = Client()
    staff_session.force_login(staff)
    path = f"/api/crm/captures/{capture.pk}"
    reassigned = staff_session.post(
        path, {"action": "assign", "advisor_id": current_advisor.pk, "revision": capture.revision},
        content_type="application/json",
    )
    assert reassigned.status_code == 200
    calls = {}

    def transport(request):
        body = json.loads(request.content)
        if request.url.path.endswith("/getChat"):
            assert str(body["chat_id"]) == "98765"
            return httpx.Response(200, json={"ok": True, "result": {"id": 98765, "type": "private"}})
        if request.url.path.endswith("/sendMessage"):
            calls["telegram"] = body
            return httpx.Response(403, json={"ok": False, "error_code": 403})
        calls["whatsapp"] = body
        return httpx.Response(200, json={"messages": [{"id": "wamid.pipeline"}]})

    deliver(email.pk)
    with httpx.Client(transport=httpx.MockTransport(transport)) as provider:
        deliver(telegram.pk, client=provider)
        deliver(whatsapp.pk, client=provider)
    for status in ("delivered", "read", "failed"):
        signed_status(settings, whatsapp, calls["whatsapp"]["biz_opaque_callback_data"], status)
    assert str(calls["telegram"]["chat_id"]) == "98765"
    assert f"/crm?capture={capture.pk}" in calls["telegram"]["text"]
    assert current_session.get(path).status_code == 200
    assert old_session.get(path).status_code == 403
    assert Client().get(path).status_code == 403
    notices = {row["id"]: row for row in current_session.get(path).json()["deliveries"]}
    assert notices[telegram.pk]["status"] == "failed" and notices[telegram.pk]["can_retry"]
    assert notices[email.pk]["status"] == "sent" and not notices[email.pk]["can_retry"]
    assert notices[whatsapp.pk]["status"] == "read" and not notices[whatsapp.pk]["can_retry"]
    pending = current_session.get("/api/crm/pending-work").json()
    assert any(item["action"] == "notification" and str(telegram.pk) in item["reason"] for item in pending)


def test_team_incidents_are_scoped_and_remain_until_their_own_resolution(owner):
    capture, staff = approved(owner)
    user, advisor, _ = advisor_account(capture.advisor)
    other, _, _ = advisor_account(email="unrelated-notice@example.test")
    conversation = Conversation.objects.create(browser_id=uuid.uuid4(), advisor=advisor)
    notice = conversation_notice(conversation, "new_interest", "test:incident:one")
    notice.status = "blocked"
    notice.save()
    newer = conversation_notice(conversation, "new_interest", "test:incident:two")
    newer.status = "sent"
    newer.save()
    assert any(t["action"] == "team_notification" for t in pending_work(user))
    assert not any(t["action"] == "team_notification" for t in pending_work(other))
    assert str(conversation.pk) in attention(user, None)["prospects"]
    notice.status = "sent"
    notice.save()
    assert not any(t["action"] == "team_notification" for t in pending_work(staff))


@pytest.mark.parametrize("audience", ["capture", "conversation"])
@pytest.mark.parametrize("fail_at", ["getChat", "sendMessage"])
def test_both_team_paths_share_transport_failure_semantics(owner, settings, audience, fail_at):
    capture, _ = approved(owner)
    capture.advisor.telegram_chat_id = "12345"
    capture.advisor.save()
    settings.TELEGRAM_BOT_TOKEN = "test"
    if audience == "capture":
        from datalayer.team_notices import capture_notice

        row = capture_notice(capture, "Exclusividad aceptada")
    else:
        conversation = Conversation.objects.create(browser_id=uuid.uuid4(), advisor=capture.advisor)
        row = conversation_notice(conversation, "human_request", "test:shared-transport")

    def transport(request):
        if request.url.path.endswith(fail_at):
            raise httpx.ReadTimeout("do not log message or secret", request=request)
        return httpx.Response(200, json={"ok": True, "result": {"id": 12345, "type": "private"}})

    with httpx.Client(transport=httpx.MockTransport(transport)) as client:
        if audience == "capture":
            deliver(row.pk, client=client)
        else:
            deliver_notification(row.pk, client=client)
    row.refresh_from_db()
    assert row.status == ("failed" if fail_at == "getChat" else "uncertain")


def test_visit_advisor_can_resolve_own_notice_without_conversation_access(setup):
    from datalayer.models import Appointment
    from datalayer.notifications import appointment_result

    conversation, prop, conn, start = setup
    user, _, client = advisor_account(conn.advisor)
    other, _, unrelated = advisor_account(email="another-visit-notice@example.test")
    visit = Appointment.objects.create(
        conversation=conversation,
        prospect=conversation.prospect,
        property=prop,
        advisor=conn.advisor,
        connection=conn,
        connection_generation=conn.generation,
        start=start,
        end=start + timedelta(hours=1),
        status="confirmed",
    )
    appointment_result(visit, "own-notice", "Private team facts", notify_client=False)
    notice = Notification.objects.get(advisor=conn.advisor)
    notice.status = "blocked"
    notice.save()
    assert client.get(f"/api/crm/conversations/{conversation.pk}").status_code == 403
    task = next(t for t in pending_work(user) if t["action"] == "team_notification")
    assert task["href"] == f"/crm?appointment={visit.pk}"
    assert task["can_retry"] and task["conversation_id"] is None and task["prospect_id"] is None
    assert str(visit.pk) in attention(user, None)["appointments"]
    assert str(conversation.pk) not in attention(user, None)["prospects"]
    assert not any(t["action"] == "team_notification" for t in pending_work(other))
    path = f"/api/crm/notifications/{notice.pk}/retry"
    assert unrelated.post(path, data="{}", content_type="application/json").status_code == 403
    assert client.post(path, data="{}", content_type="application/json").status_code == 200
    assert client.get(f"/api/crm/conversations/{conversation.pk}").status_code == 403
