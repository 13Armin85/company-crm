from datetime import datetime
from unittest.mock import patch

import pytest
from django.conf import settings
from django.http import HttpResponse
from django.test import RequestFactory, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from plane.app.services import ticket_core as core
from plane.app.services.entity_issue_types import phone_interval, _with_phone_reason
from plane.app.services.ticket_actions import administrator_candidates, selected_administrators
from plane.authentication.middleware.session import SessionMiddleware
from plane.db.models import OrganizationUnit, OrganizationUnitMember, WorkflowExtension
from .test_ticket_five import org, ticket, grant
from .test_entity_engine import engine

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_extension_recipients_follow_grants_instead_of_management_or_sales_titles(org):
    workspace = org['workspace']
    management = OrganizationUnit.objects.create(workspace=workspace, title='مدیریت', manager=org['admin'])
    OrganizationUnitMember.objects.create(unit=management, user=org['upper'])
    sales = OrganizationUnit.objects.create(workspace=workspace, title='فروش و خدمات', parent=management, manager=org['manager'])
    OrganizationUnitMember.objects.create(unit=sales, user=org['employee'])
    assert not administrator_candidates(workspace).exists()
    grant(org["manager"], "Ticket.Extension.Review")
    assert set(administrator_candidates(workspace).values_list('id', flat=True)) == {org['manager'].id}
    assert selected_administrators(workspace, org['employee'], [str(org['manager'].id)]) == [org['manager']]
    with pytest.raises(ValidationError):selected_administrators(workspace, org['employee'], [str(org['colleague'].id)])
    row = ticket(org, org['employee'])
    extension = WorkflowExtension.objects.create(issue=row, scope='ticket', requested_by=org['employee'], approver=org['admin'], minutes=60, reason='test', previous_target_at=timezone.now(), requested_target_at=timezone.now()+timezone.timedelta(hours=1))
    extension.recipients.set([org['admin'], org['manager']])
    assert core.approver_ok(org['manager'], extension, workspace)
    assert not core.approver_ok(org['employee'], extension, workspace)


def test_phone_interval_uses_company_timezone_and_rejects_reversed_or_missing_times(org):
    data={'ticket_phone_date':'2026-12-10','ticket_phone_from':'09:15','ticket_phone_to':'10:05'}
    result=phone_interval(data,org['workspace'])
    assert datetime.fromisoformat(result['ticket_phone_ended_at'])-datetime.fromisoformat(result['ticket_phone_started_at'])==timezone.timedelta(minutes=50)
    assert result['ticket_phone_started_at'].endswith('+03:30')
    for bad in [{**data,'ticket_phone_to':'09:00'},{**data,'ticket_phone_from':''},{**data,'ticket_phone_date':'invalid'}]:
        with pytest.raises(ValidationError):phone_interval(bad,org['workspace'])


def test_phone_layout_conversion_preserves_other_fields_and_is_idempotent():
    old={'sections':[{'id':'main','bindings':[{'field':'title'},{'field':'ticket_phone_started_at'},{'field':'ticket_phone_ended_at'}]}]}
    new,changed=_with_phone_reason(old)
    assert changed and len(old['sections'][0]['bindings'])==3
    fields={b['field'] for s in new['sections'] for b in s['bindings']}
    assert {'title','ticket_phone_date','ticket_phone_from','ticket_phone_to'}<=fields
    assert 'ticket_phone_started_at' not in fields
    assert _with_phone_reason(new)[1] is False


def test_phone_form_stores_real_interval_and_does_not_create_a_deadline(engine):
    from plane.db.models import Issue, EntityRecord
    workspace,actor,client=engine
    with patch('plane.app.services.ticket_core.customers_of',return_value=[{'id':str(actor.id)}]), patch('plane.app.services.support_activities.create') as activity:
        response=client.post(f'/api/workspaces/{workspace.slug}/engine/entities/ticket/records/',{
            'subtype':'ticket-phone','values':{'title':'ثبت تماس','ticket_phone_reason':'guidance','ticket_phone_date':'2026-12-10','ticket_phone_from':'09:15','ticket_phone_to':'10:05'}
        },format='json')
    assert response.status_code==201,response.data
    row=Issue.objects.get(id=response.data['id'])
    assert row.target_minutes is None and row.target_at is None
    assert activity.call_args.args[2]['starts_at']=='2026-12-10T09:15:00+03:30'
    assert activity.call_args.args[2]['ends_at']=='2026-12-10T10:05:00+03:30'
    assert EntityRecord.objects.get(source_id=row.id).data['ticket_phone_date']=='2026-12-10'
    count=Issue.objects.count()
    for invalid in ['invalid',{'days':0,'hours':2}]:
        response=client.post(f'/api/workspaces/{workspace.slug}/engine/entities/ticket/records/',{
            'subtype':'ticket-phone','target_duration':invalid,'values':{'title':'تماس نامعتبر','ticket_phone_reason':'guidance','ticket_phone_date':'2026-12-10','ticket_phone_from':'11:15','ticket_phone_to':'12:05'}
        },format='json')
        assert response.status_code==400,response.data
        assert Issue.objects.count()==count


def test_each_ticket_subtype_can_publish_its_own_workflow(org):
    from plane.app.services import workflow_actions, workflow_engine
    from plane.db.models import EntityType
    workspace=org['workspace']
    root=EntityType.objects.get(workspace=workspace,code='ticket')
    for subtype in root.subtypes.filter(is_active=True):
        definition,version=workflow_actions.create_definition(workspace,org['admin'],{'entity':'ticket','subtype':subtype.code,'title':subtype.title,'kind':'standard'})
        workflow_actions.publish(workspace,org['admin'],version.id,{})
        assert workflow_engine.definition_for(root,subtype).id==definition.id


@override_settings(SESSION_COOKIE_AGE=28800,SESSION_EXPIRE_AT_BROWSER_CLOSE=True)
def test_sessions_have_an_absolute_server_deadline_and_browser_session_cookie(org):
    from plane.db.models.session import SessionStore
    session=SessionStore();session['_auth_user_id']=str(org['employee'].id);session['_crm_expires_at']=2000;session.set_expiry(0);session.save()
    middleware=SessionMiddleware(lambda request:HttpResponse())
    request=RequestFactory().get('/api/users/me/');request.COOKIES[settings.SESSION_COOKIE_NAME]=session.session_key
    with patch('plane.authentication.middleware.session.time.time',return_value=1999):middleware.process_request(request)
    assert request.session['_crm_expires_at']==2000
    assert request.session.get_expire_at_browser_close()
    with patch('plane.authentication.middleware.session.time.time',return_value=2001):middleware.process_request(request)
    assert '_auth_user_id' not in request.session
