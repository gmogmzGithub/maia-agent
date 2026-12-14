import json
import uuid
from datetime import timedelta

import httpx
import pytest
from django.db import transaction
from django.test import Client
from django.utils import timezone

from datalayer import closings
from datalayer.capture_catalog import CONTRACT_VERSION
from datalayer.captures import accept, expire, output, owner_request, review
from datalayer.inventory import set_publication
from datalayer.models import Advisor, Appointment, Capture, WhatsAppTemplate
from datalayer.owner_notices import capture_event, timeline
from tests.test_appointments import setup as setup  # noqa: F401
from tests.test_capture import approved
from tests.test_capture import owner as owner  # noqa: F401
from tests.test_closings import confirm, draft
from tests.test_closings import team as team  # noqa: F401
from worker.capture_delivery import deliver

pytestmark = pytest.mark.django_db(transaction=True)


def pairs(capture, title):
    rows = capture.deliveries.filter(subject=title)
    assert rows.count() == 2
    assert set(rows.values_list('channel', flat=True)) == {'email', 'whatsapp'}
    return rows


def accepted(owner):
    capture, staff = approved(owner)
    return accept(capture.pk, owner, capture.revision, CONTRACT_VERSION), staff


def test_owner_gets_receipt_acceptance_and_every_publication_transition(owner):
    capture, _ = accepted(owner)
    pairs(capture, 'Recibimos tu propiedad')
    pairs(capture, 'Recibimos tu aceptación de exclusividad')
    set_publication(capture.property_id, True)
    first = capture.deliveries.filter(attachment__notice='published').count()
    set_publication(capture.property_id, True)
    assert capture.deliveries.filter(attachment__notice='published').count() == first == 2
    set_publication(capture.property_id, False)
    pairs(capture, 'Tu propiedad dejó de estar publicada')
    set_publication(capture.property_id, True)
    assert capture.deliveries.filter(attachment__notice='published').count() == 4
    assert len([item for item in timeline(capture) if item['notice'] == 'published']) == 2


@pytest.mark.parametrize('action,title', [
    ('reject', 'Tu solicitud no fue aprobada'),
    ('withdraw', 'Tu propiedad fue retirada'),
    ('update', 'Actualizamos los datos de tu propiedad'),
])
def test_team_updates_notify_owner_without_leaking_internal_notes(owner, action, title):
    capture, staff = approved(owner)
    review(capture.pk, staff, {'action':action,'revision':capture.revision,'data':capture.data,
                              'summary':'PRIVATE CRM REASON','review_notes':'PRIVATE STAFF NOTES'})
    for row in pairs(capture, title):
        assert 'PRIVATE' not in row.body and 'PRIVATE' not in json.dumps(row.attachment)
        assert f'/propietarios?capture={capture.pk}' in row.body
    assert 'PRIVATE' not in json.dumps(timeline(capture))


def test_owner_request_is_acknowledged_then_resolution_notified(owner):
    capture, staff = accepted(owner)
    set_publication(capture.property_id, True)
    capture.refresh_from_db()
    capture = owner_request(capture.pk, owner, 'withdraw', 'PRIVATE OWNER MESSAGE')
    capture.property.refresh_from_db()
    assert capture.property.published and capture.property.withdrawn_at is None
    pairs(capture, 'Recibimos tu solicitud de retirada')
    capture = review(capture.pk, staff, {'action':'withdraw','revision':capture.revision})
    pairs(capture, 'Tu propiedad fue retirada')
    capture = review(capture.pk, staff, {'action':'resolve_request','revision':capture.revision})
    pairs(capture, 'Tu solicitud fue atendida')


def test_only_communicated_valuation_and_real_assignment_changes_notify(owner):
    capture, staff = approved(owner)
    before = capture.deliveries.count()
    capture = review(capture.pk, staff, {'action':'assign','advisor_id':capture.advisor_id,'revision':capture.revision})
    assert capture.deliveries.count() == before
    capture = review(capture.pk, staff, {'action':'valuation','valuation':'123000','revision':capture.revision})
    assert capture.deliveries.count() == before
    capture = review(capture.pk, staff, {'action':'valuation','valuation':'124000','communicated':True,'revision':capture.revision})
    pairs(capture, 'Tu opinión de valor está disponible')
    other = Advisor.objects.create(name='New advisor')
    review(capture.pk, staff, {'action':'assign','advisor_id':other.pk,'revision':capture.revision})
    pairs(capture, 'Cambió el asesor de tu propiedad')


def test_expiration_is_notified_and_failed_transaction_never_sends(owner):
    capture, staff = accepted(owner)
    before = capture.deliveries.count()
    with pytest.raises(RuntimeError), transaction.atomic():
        review(capture.pk, staff, {'action':'withdraw','revision':capture.revision})
        raise RuntimeError('rollback')
    assert capture.deliveries.count() == before
    capture.agreements.update(expires_at=timezone.now()-timedelta(seconds=1))
    expire(capture.pk)
    pairs(capture, 'Venció la exclusividad de tu propiedad')


def test_same_event_is_idempotent_and_poc_records_all_channels(owner, settings, monkeypatch):
    settings.DEBUG, settings.PHONE_VERIFICATION_SIMULATED = True, True
    settings.CAPTURE_EMAIL_PROVIDER = 'django'
    capture, _ = approved(owner)
    event = capture.events.get(action='submitted')
    before = capture.deliveries.count()
    capture_event(capture, event)
    assert capture.deliveries.count() == before
    monkeypatch.setattr('worker.owner_whatsapp.send', lambda *a,**k: pytest.fail('POC never sends'))
    for row in pairs(capture, 'Recibimos tu propiedad'):
        deliver(row.pk)
    entry = next(item for item in output(capture)['owner_updates'] if item['title']=='Recibimos tu propiedad')
    assert {row['channel']:row['status'] for row in entry['channels']} == {'email':'sent','whatsapp':'simulated'}


def test_generic_whatsapp_template_freezes_update_and_timestamp(owner, settings):
    settings.PHONE_VERIFICATION_SIMULATED = False
    settings.WHATSAPP_ACCESS_TOKEN, settings.WHATSAPP_PHONE_NUMBER_ID = 'test', 'test'
    settings.WHATSAPP_API_VERSION, settings.WHATSAPP_OWNER_UPDATE_TEMPLATE = 'v21.0','owner_update'
    WhatsAppTemplate.objects.create(name='owner_update',language=settings.WHATSAPP_OWNER_LANGUAGE,status='APPROVED',synced_at=timezone.now())
    capture, _ = approved(owner)
    row = pairs(capture, 'Recibimos tu propiedad').get(channel='whatsapp')
    def respond(request):
        assert not transaction.get_connection().in_atomic_block
        body=json.loads(request.content)
        assert body['template']['name']=='owner_update'
        params=body['template']['components'][0]['parameters']
        assert [param['text'] for param in params]==[row.attachment['title'],row.attachment['public_message'],row.attachment['when']]
        return httpx.Response(200,json={'messages':[{'id':'wamid.update'}]})
    deliver(row.pk,client=httpx.Client(transport=httpx.MockTransport(respond)))
    row.refresh_from_db()
    assert row.status=='sent' and row.provider_id=='wamid.update'


def test_recorded_visit_result_notifies_owner_and_hides_prospect_data(owner, setup):
    conversation, prop, connection, _ = setup
    capture = Capture.objects.create(owner=owner,property=prop,advisor=prop.advisor,status='published',data={'title':prop.title})
    start=timezone.now()-timedelta(hours=2)
    visit=Appointment.objects.create(conversation=conversation,prospect=conversation.prospect,property=prop,
        advisor=connection.advisor,connection=connection,connection_generation=connection.generation,
        start=start,end=start+timedelta(hours=1),status='confirmed')
    client=Client()
    from datalayer.models import User
    client.force_login(User.objects.create_user('staff@example.test',is_staff=True))
    response=client.post(f'/api/crm/appointments/{visit.pk}/change',data=json.dumps({'action':'done','confirmed':True,'request_id':str(uuid.uuid4())}),content_type='application/json')
    assert response.status_code==200
    for row in pairs(capture,'Se realizó una visita a tu propiedad'):
        assert conversation.prospect.phone not in row.body and 'google' not in row.body


def test_confirming_and_annulling_closing_notifies_property_owner(owner, team):
    from tests.test_closings import offer
    prop=offer()
    capture=Capture.objects.create(owner=owner,property=prop,status='published',data={'title':prop.title})
    row=draft(team,origin='current',offer_id=prop.pk)
    row=confirm(team,row)
    pairs(capture,'Terminó la comercialización de tu propiedad')
    closings.command(team[1],row['id'],action='annul',request_id=uuid.uuid4(),revision=row['revision'],reason='PRIVATE CLOSING REASON')
    for notice in pairs(capture,'Se anuló el registro de cierre'):
        assert 'PRIVATE' not in notice.body


def test_interest_is_notified_once_without_disclosing_the_conversation(owner):
    from datalayer.models import Conversation
    from datalayer.prospects import record_interest
    capture, _ = accepted(owner)
    set_publication(capture.property_id, True)
    conversation = Conversation.objects.create(browser_id=uuid.uuid4())
    record_interest(conversation, {'property_ids':[capture.property_id]})
    record_interest(conversation, {'property_ids':[capture.property_id]})
    for row in pairs(capture, 'Hay interés en tu propiedad'):
        assert str(conversation.pk) not in row.body
    assert str(conversation.pk) not in json.dumps(timeline(capture))


def test_new_event_types_get_safe_default_notice_instead_of_being_silently_lost(owner):
    from datalayer.capture_events import record_change as record_capture
    capture, staff = approved(owner)
    record_capture(capture, staff, 'future_public_update', 'PRIVATE SUMMARY NEVER COPIED')
    for row in pairs(capture, 'Tu expediente de propiedad tiene una actualización'):
        assert 'PRIVATE' not in row.body


def test_update_template_rejects_mismatched_shape(owner, settings):
    from worker.owner_whatsapp import supports
    settings.PUBLIC_BASE_URL='https://example.test'
    settings.WHATSAPP_OWNER_UPDATE_TEMPLATE='owner_update'
    components=[{'type':'BODY','text':'Actualización {{1}} {{2}} {{3}}'}, {'type':'BUTTONS','buttons':[{'type':'URL','url':'https://example.test/propietarios?capture={{1}}'}]}]
    assert supports('owner_update', components)
    components[0]['text']='Incorrecto {{1}}'
    assert not supports('owner_update', components)


def test_timeline_orders_real_instants_across_midnight_and_timezones(owner):
    from datetime import datetime

    from datalayer.owner_notices import update
    capture, _ = approved(owner)
    capture.deliveries.all().delete()
    update(capture, 'older', 'Older', 'Primero', occurred_at=datetime.fromisoformat('2026-12-14T00:00:00+00:00'))
    update(capture, 'newer', 'Newer', 'Después', occurred_at=datetime.fromisoformat('2026-12-13T18:01:00-06:00'))
    assert [item['title'] for item in timeline(capture)] == ['Newer', 'Older']
