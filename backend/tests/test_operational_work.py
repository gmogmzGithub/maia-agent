import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep

import httpx
import pytest
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import connection, connections, transaction
from django.test import Client

from datalayer import team
from datalayer.access import scope
from datalayer.capture_catalog import CONTRACT_VERSION
from datalayer.captures import accept, notify, review
from datalayer.models import Advisor, CaptureDelivery, Conversation, Prospect, User
from datalayer.pending_work import pending_work
from datalayer.publication_authorization import authorize, publish
from tests.test_appointments import setup as setup  # noqa: F401
from tests.test_capture import approved
from tests.test_capture import owner as owner  # noqa: F401
from worker.capture_delivery import deliver
from worker.tasks import publish_authorized_capture

pytestmark = pytest.mark.django_db(transaction=True)


def advisor_account(advisor=None, email='advisor@example.test'):
    user = User.objects.create_user(email, 'a-very-long-invitation-pass', is_staff=True, crm_role='advisor')
    row = advisor or Advisor.objects.create(name=email)
    row.user = user
    row.save()
    client = Client()
    client.force_login(user)
    return user, row, client


def test_legacy_capture_remains_manual_and_task_read_does_not_resolve(owner):
    capture, staff = approved(owner)
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    publish(capture.pk)
    capture.property.refresh_from_db()
    assert not capture.property.published
    client = Client()
    client.force_login(staff)
    for _ in range(2):
        tasks = client.get('/api/crm/pending-work').json()
        assert len([task for task in tasks if task['action'] == 'publish']) == 1
        assert client.get(f'/api/crm/captures/{capture.pk}').status_code == 200
    assert str(capture.pk) in client.get('/api/crm/attention').json()['captures']


def test_explicit_authorization_publishes_once_after_acceptance(owner):
    capture, staff = approved(owner)
    authorize(capture, staff, True)
    capture.save()
    publish(capture.pk)  # Cannot bypass explicit acceptance.
    capture.refresh_from_db()
    assert not capture.property.published
    # Re-authorize after attempted premature job; real queue starts only on acceptance.
    authorize(capture, staff, True)
    capture.save()
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    assert capture.publication_authorization['state'] == 'queued'
    publish(capture.pk)
    publish(capture.pk)
    capture.refresh_from_db()
    assert capture.status == 'published' and capture.property.published
    assert capture.events.filter(action='automatic_publication').count() == 1
    assert capture.deliveries.filter(attachment__notice='published').count() == 2
    assert not [task for task in pending_work(staff) if task['action'] == 'publish']


@pytest.mark.parametrize("first", ["manual", "automatic"])
def test_manual_and_automatic_publication_compete_without_duplicate_notices(owner, first):
    capture, staff = approved(owner)
    authorize(capture, staff, True)
    capture.save(update_fields=["publication_authorization"])
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    path = f"/api/crm/captures/{capture.pk}"
    crm = Client()
    crm.force_login(staff)
    customer = Client()
    customer.force_login(owner)
    assert crm.get(path).json()["publication_authorization"]["state"] == "queued"
    manual_responses = []

    def manual():
        manual_responses.append(crm.post(
            path, {"action": "publish", "revision": capture.revision}, content_type="application/json"
        ))

    def automatic():
        publish_authorized_capture(str(capture.pk))

    contender_pid = Queue()

    def compete(operation):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                contender_pid.put(cursor.fetchone()[0])
            operation()
        finally:
            connections.close_all()

    winner, contender = (manual, automatic) if first == "manual" else (automatic, manual)
    with ThreadPoolExecutor(max_workers=1) as executor:
        with transaction.atomic():
            winner()
            result = executor.submit(compete, contender)
            pid = contender_pid.get(timeout=5)
            deadline = monotonic() + 5
            with connection.cursor() as cursor:
                while True:
                    cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", [pid])
                    if cursor.fetchone()[0]:
                        break
                    assert not result.done(), "Contender should wait for the publication lock"
                    assert monotonic() < deadline, "Publication lock contention was not observed"
                    sleep(0.02)
        result.result(timeout=5)

    (response,) = manual_responses
    assert response.status_code == 200, response.content
    assert response.json()["publication_authorization"]["state"] == "published"
    record = crm.get(path).json()
    assert record["status"] == record["publication_authorization"]["state"] == "published"
    owner_record = customer.get(f"/api/capture/requests/{capture.pk}").json()
    assert owner_record["status"] == owner_record["publication_authorization"]["state"] == "published"
    assert Client().get(f"/api/properties/{capture.property_id}").status_code == 200
    assert [event["action"] for event in record["events"]].count("publication_published") == 1
    assert sorted(
        notice["channel"] for notice in record["deliveries"]
        if notice["subject"] in {"Captación: Propiedad publicada", "Tu propiedad ya está publicada"}
    ) == ["email", "telegram", "whatsapp"]


@pytest.mark.parametrize('failure', ['changed', 'request', 'photos', 'withdrawn', 'expired'])
def test_automatic_publication_stops_with_actionable_reason(owner, failure):
    capture, staff = approved(owner)
    authorize(capture, staff, True)
    capture.save()
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    if failure == 'changed':
        capture.data = {**capture.data, 'price': '999'}
    elif failure == 'request':
        capture.pending_request = {'kind': 'withdraw'}
    elif failure == 'photos':
        capture.assets.all().delete()
    elif failure == 'withdrawn':
        from django.utils import timezone
        capture.property.withdrawn_at = timezone.now()
        capture.property.save()
    elif failure == 'expired':
        from datetime import timedelta

        from django.utils import timezone
        capture.agreements.update(expires_at=timezone.now()-timedelta(seconds=1))
    capture.save()
    publish(capture.pk)
    capture.refresh_from_db()
    assert not capture.property.published
    assert capture.publication_authorization['state'] == 'blocked'
    assert capture.publication_authorization['reason']
    assert any(task['action'] == 'publish' for task in pending_work(staff))
    assert not capture.deliveries.filter(attachment__notice='published').exists()


def test_capture_private_paths_and_commercial_inventory_are_scoped(owner):
    capture, staff = approved(owner)
    user, advisor, client = advisor_account()
    assert client.get('/api/crm/captures').json()['captures'] == []
    for path in [f'/api/crm/captures/{capture.pk}', f'/api/crm/properties/{capture.property_id}/result', '/api/crm/easybroker/connections', '/api/crm/closings/identities', '/api/crm/team']:
        assert client.get(path).status_code == 403, path
    assert client.get(f'/api/capture/requests/{capture.pk}/contract').status_code == 404
    asset = capture.assets.first()
    assert client.get(f'/api/capture/assets/{asset.pk}').status_code == 404
    result = client.get('/api/crm/properties').json()[0]
    assert result['title'] and result['capture_id'] is None and not result['internal_notes']
    assert not result['private_data']['private_address']
    assert not [t for t in client.get('/api/crm/pending-work').json() if t['title'] == capture.data['title']]
    capture.advisor = advisor
    capture.save()
    assert client.get(f'/api/crm/captures/{capture.pk}').status_code == 200
    assert client.get(f'/api/capture/requests/{capture.pk}/contract').status_code == 200
    assert client.get(f'/api/capture/assets/{asset.pk}').status_code == 200
    with pytest.raises(PermissionDenied):
        review(capture.pk, advisor_account(email='another@example.test')[0], {'revision': capture.revision, 'action':'reject'})


def test_prospect_assignment_controls_conversation_not_previous_advisor(owner):
    user, advisor, client = advisor_account()
    other = Advisor.objects.create(name='Other')
    prospect = Prospect.objects.create(phone='+523312345678', advisor=other)
    conversation = Conversation.objects.create(browser_id=uuid.uuid4(), prospect=prospect, advisor=advisor, human_requested=True)
    assert not scope(Conversation.objects.all(), user, 'conversation').exists()
    assert client.get('/api/crm/prospects').json() == []
    assert client.get(f'/api/crm/conversations/{conversation.pk}').status_code == 403
    prospect.advisor = advisor
    prospect.save()
    assert client.get(f'/api/crm/conversations/{conversation.pk}').status_code == 200
    assert client.get('/api/crm/prospects').json()[0]['id'] == prospect.pk
    assert client.put('/api/crm/booking-policy', data=json.dumps({'notice_hours':0,'horizon_days':5}), content_type='application/json').status_code == 403
    assert client.get('/api/crm/not-a-known-capability').status_code == 403


def test_appointments_allow_both_responsible_advisors_without_leaking_conversation(setup):
    from datetime import timedelta

    from datalayer.models import Appointment
    conversation, prop, connection, start = setup
    visit = Appointment.objects.create(conversation=conversation, prospect=conversation.prospect, property=prop,
        advisor=connection.advisor, connection=connection, connection_generation=connection.generation,
        start=start, end=start+timedelta(hours=1), status='confirmed')
    user, _, client = advisor_account(prop.advisor)
    assert client.get('/api/crm/appointments').json()[0]['id'] == str(visit.pk)
    assert client.get(f'/api/crm/conversations/{conversation.pk}').status_code == 403
    _, _, client2 = advisor_account(conversation.prospect.advisor, email='prospect-advisor@example.test')
    assert client2.get('/api/crm/appointments').json()[0]['id'] == str(visit.pk)
    _, _, client3 = advisor_account(email='unrelated@example.test')
    assert client3.get('/api/crm/appointments').json() == []
    assert client3.post(f'/api/crm/appointments/{visit.pk}/change', data=json.dumps({'action':'done','confirmed':True,'request_id':str(uuid.uuid4())}), content_type='application/json').status_code == 403


def test_team_invitation_reuses_owner_and_is_single_use(owner):
    admin = User.objects.create_user('admin@example.test', is_staff=True, crm_role='admin')
    advisor = Advisor.objects.create(name='Owner joins team')
    team.invite(admin, advisor.pk, owner.email)
    row = CaptureDelivery.objects.get(attachment__kind='team_invitation')
    token = row.body.split('token=')[1]
    with pytest.raises(ValueError):
        team.accept(token, 'wrong-password')
    user = team.accept(token, 'some-long-safe-password')
    assert user.pk == owner.pk and user.crm_role == 'advisor' and user.verified_phone == owner.verified_phone
    advisor.refresh_from_db()
    assert advisor.user_id == owner.pk and advisor.invitation_nonce is None
    with pytest.raises(Advisor.DoesNotExist):
        team.accept(token, 'some-long-safe-password')


def test_team_invitation_new_identity_and_admin_preservation(owner):
    admin = User.objects.create_user('admin@example.test', is_staff=True, is_superuser=True, crm_role='admin')
    advisor = Advisor.objects.create(name='New')
    team.invite(admin, advisor.pk, 'new@example.test')
    token = CaptureDelivery.objects.latest('pk').body.split('token=')[1]
    assert team.accept(token, 'safe-long-password-for-new-identity').crm_role == 'advisor'
    advisor2 = Advisor.objects.create(name='Admin')
    team.invite(admin, advisor2.pk, admin.email)
    token = CaptureDelivery.objects.latest('pk').body.split('token=')[1]
    admin.set_password('safe-long-admin-password')
    admin.save()
    assert team.accept(token, 'safe-long-admin-password').crm_role == 'admin'
    with pytest.raises(signing.BadSignature):
        team.invitation('tampered')


def test_telegram_acceptance_notice_records_provider_receipt(owner, settings):
    capture, _ = approved(owner)
    capture.advisor.telegram_chat_id = '12345'
    capture.advisor.save()
    row = notify(capture, 'Exclusividad aceptada')
    settings.TELEGRAM_BOT_TOKEN = 'test'
    def respond(request):
        return httpx.Response(200, json={'ok':True, 'result': {'id':12345, 'type':'private'} if request.url.path.endswith('getChat') else {'message_id':678}})
    deliver(row.pk, client=httpx.Client(transport=httpx.MockTransport(respond)))
    row.refresh_from_db()
    assert (row.status, row.provider, row.provider_id, row.attempts) == ('sent','telegram','678',1)
    assert 'Lista para publicar' in row.body and f'/crm?capture={capture.pk}' in row.body


def test_late_job_never_republishes_after_manual_unpublish(owner):
    from datalayer.inventory import set_publication
    capture, staff = approved(owner)
    authorize(capture, staff, True)
    capture.save()
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    publish(capture.pk)
    set_publication(capture.property_id, False, actor=staff)
    publish(capture.pk)
    capture.refresh_from_db()
    assert not capture.property.published
    assert capture.publication_authorization['state'] == 'cancelled'


def test_invitation_reissue_invalidates_old_link_and_pending_email(owner):
    admin = User.objects.create_user('admin@example.test', is_staff=True)
    advisor = Advisor.objects.create(name='New')
    team.invite(admin, advisor.pk, 'new@example.test')
    old = CaptureDelivery.objects.latest('pk')
    team.invite(admin, advisor.pk, 'new@example.test')
    with pytest.raises(Advisor.DoesNotExist):
        team.invitation(old.body.split('token=')[1])
    deliver(old.pk)
    old.refresh_from_db()
    assert old.status == 'superseded' and old.attempts == 0


def test_approval_explicitly_records_default_ui_authorization(owner):
    from datalayer.captures import submit
    from tests.test_capture import draft
    capture = draft(owner)
    capture = submit(capture.pk, owner, capture.revision)
    staff = User.objects.create_user('admin@example.test', is_staff=True)
    capture = review(capture.pk, staff, {'action':'approve', 'revision':capture.revision,
        'representation_verified':True, 'authorize_publication':True})
    assert capture.publication_authorization['actor_id'] == staff.pk
    assert capture.publication_authorization['state'] == 'waiting'


def test_technical_publication_failure_preserves_permission_and_retries_safely(owner, monkeypatch):
    from datalayer import publication_authorization
    from worker.tasks import publish_authorized_capture
    capture, staff = approved(owner)
    authorize(capture, staff, True)
    capture.save()
    capture = accept(capture.pk, owner, capture.revision, CONTRACT_VERSION)
    def fail(*args):
        raise RuntimeError('test transient failure')
    real_publish = publication_authorization.publish
    monkeypatch.setattr(publication_authorization, 'publish', fail)
    with pytest.raises(RuntimeError):
        publish_authorized_capture(str(capture.pk))
    capture.refresh_from_db()
    assert capture.publication_authorization['state'] == 'technical_error'
    assert capture.publication_authorization['actor_id'] == staff.pk
    monkeypatch.setattr(publication_authorization, 'publish', real_publish)
    publish_authorized_capture(str(capture.pk))
    capture.refresh_from_db()
    assert capture.status == 'published'


def test_property_advisor_can_use_appointment_participant_without_private_prospect_access(setup):
    from datetime import timedelta

    from datalayer.access import require_buyer
    from datalayer.models import Appointment
    conversation, prop, connection, start = setup
    Appointment.objects.create(conversation=conversation, prospect=conversation.prospect, property=prop,
        advisor=connection.advisor, connection=connection, connection_generation=connection.generation,
        start=start, end=start+timedelta(hours=1), status='confirmed')
    user, _, client = advisor_account(prop.advisor)
    response = client.get(f'/api/crm/properties/{prop.pk}/participants')
    assert response.status_code == 200
    assert response.json() == [{'id': conversation.prospect_id, 'name':'', 'phone':conversation.prospect.phone}]
    assert client.get(f'/api/crm/prospects/{conversation.prospect_id}').status_code == 403
    assert client.get(f'/api/crm/properties/{prop.pk}/visits').status_code == 200
    require_buyer(user, conversation.prospect_id, prop.pk)


def test_admin_reassignment_moves_private_access_without_new_approval(owner):
    capture, staff = approved(owner)
    first_user, first_advisor, first = advisor_account(capture.advisor)
    second_user, second_advisor, second = advisor_account(email='second@example.test')
    capture = review(capture.pk, staff, {'action':'assign','revision':capture.revision,'advisor_id':second_advisor.pk})
    assert capture.status == 'approved'
    assert first.get(f'/api/crm/captures/{capture.pk}').status_code == 403
    assert second.get(f'/api/crm/captures/{capture.pk}').status_code == 200
    with pytest.raises(ValueError):
        review(capture.pk, second_user, {'action':'assign','revision':capture.revision,'advisor_id':first_advisor.pk})
