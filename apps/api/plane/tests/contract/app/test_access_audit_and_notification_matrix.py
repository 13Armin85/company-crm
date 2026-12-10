import json
import pytest
from django.utils import timezone
from django.db import transaction
from rest_framework.test import APIRequestFactory
from plane.db.models import UserNotificationPreference, Notification, APIActivityLog, OrganizationPermission, OrganizationRole, RolePermission, UserOrganizationRole
from plane.app.services.crm_notifications import notify_members, filter_notification_batch, issue_activity_enabled
from plane.app.services.access_mutations import audit_access
from .test_ticket_five import org, client_for
from .test_crm_access_control import member

pytestmark = [pytest.mark.django_db, pytest.mark.contract]

MATRIX = [
 ('property_change','crm:workspace_task',{'issue_activity':{'field':'priority'}}),
 ('state_change','crm:workspace_task',{'issue_activity':{'field':'state','new_value':'review'}}),
 ('comment','crm:workspace_task',{'issue_activity':{'field':'comment'}}),
 ('mention','in_app:issue_activities:mentioned',{}),
 ('issue_completed','crm:workspace_task',{'issue_activity':{'field':'state','new_value':'done'}}),
 ('crm_routing','crm:ticket:referral',{}),
 ('crm_ticket_status','crm:workspace_task',{'issue_activity':{'field':'state','new_value':'review'}}),
 ('crm_workflow_action','crm:workflow',{}),
 ('crm_correspondence_action','crm:correspondence:action',{}),
 ('crm_correspondence_result','crm:correspondence:result',{}),
 ('crm_leave_result','crm:leave',{}),
 ('crm_deadline','crm:ticket:extension_approved',{}),
 ('crm_daily_report','crm:daily_report:reminder',{}),
 ('crm_portal','crm:portal:submitted',{}),
 ('crm_security','crm:login',{}),
 ('crm_team','crm:daily-idle-summary',{}),
]

@pytest.mark.parametrize('switch,sender,data',MATRIX)
def test_every_switch_stops_restarts_and_stops_again(workspace, switch, sender, data):
    user=member(workspace,'matrix-recipient')
    client=client_for(user)
    for enabled in (False,True,False):
        response=client.patch('/api/users/me/notification-preferences/',{switch:enabled},format='json')
        assert response.status_code==200 and response.data[switch] is enabled
        before=Notification.objects.filter(receiver=user).count()
        notify_members(workspace.id,[user.id],actor_id=None,sender=sender,entity_name='account',title='Matrix event',data=data)
        assert Notification.objects.filter(receiver=user).count()==before+int(enabled)
        # A queued batch must read current preferences, rather than a stale model.
        row=Notification(workspace=workspace,receiver=user,sender=sender,data=data)
        assert bool(filter_notification_batch([row])) is enabled
        row.receiver_id=str(user.id)
        assert bool(filter_notification_batch([row])) is enabled
        assert client.get('/api/users/me/notification-preferences/').data[switch] is enabled


def test_disabling_state_notifications_also_blocks_completion_and_queued_email(workspace,mocker):
    user=member(workspace,'completed-switch')
    pref=UserNotificationPreference.objects.get(user=user,workspace=None,project=None)
    pref.state_change=False;pref.save()
    assert not issue_activity_enabled(pref,'state',True)
    from plane.bgtasks.email_notification_task import send_email_notification
    acquire=mocker.patch('plane.bgtasks.email_notification_task.acquire_lock')
    send_email_notification.run('unused', {'actor':[{'issue_activity':{'field':'state','new_value':'done'}}]},str(user.id),[])
    acquire.assert_not_called()


def test_disabling_mentions_blocks_queued_email(workspace,mocker):
    user=member(workspace,'mention-switch')
    UserNotificationPreference.objects.filter(user=user,workspace=None,project=None).update(mention=False)
    from plane.bgtasks.email_notification_task import send_email_notification
    acquire=mocker.patch('plane.bgtasks.email_notification_task.acquire_lock')
    send_email_notification.run('unused', {'actor':[{'issue_activity':{'field':'mention'}}]},str(user.id),[])
    acquire.assert_not_called()


@pytest.mark.parametrize('field,switch',[('comment','comment'),('assignees','crm_routing'),('mention','mention')])
def test_independent_categories_are_not_silenced_by_property_change(workspace,field,switch):
    user=member(workspace,'independent')
    UserNotificationPreference.objects.filter(user=user,workspace=None,project=None).update(property_change=False)
    notify_members(workspace.id,[user.id],actor_id=None,sender='crm:workspace_task',entity_name='account',title='Independent',data={'issue_activity':{'field':field}})
    assert Notification.objects.filter(receiver=user).count()==1


def test_all_switches_off_mutes_every_supported_optional_event(workspace):
    user=member(workspace,'all-muted')
    values={switch:False for switch,_,_ in MATRIX}
    assert client_for(user).patch('/api/users/me/notification-preferences/',values,format='json').status_code==200
    for _,sender,data in MATRIX:
        notify_members(workspace.id,[user.id],actor_id=None,sender=sender,entity_name='account',title='Muted',data=data)
    assert not Notification.objects.filter(receiver=user).exists()


def test_role_grants_and_revokes_record_actor_before_after_and_members(org):
    w,admin,user=org['workspace'],org['admin'],org['employee']
    role=OrganizationRole.objects.create(workspace=w,name='Audited role')
    UserOrganizationRole.objects.create(workspace=w,user=user,role=role)
    permission=OrganizationPermission.objects.get(workspace=w,code='Issue.ViewAll')
    client=client_for(admin); path=f'/api/workspaces/{w.slug}/organization/roles/{role.id}/'
    for ids in ([str(permission.id)],[],[str(permission.id)]):
        response=client.patch(path,{'permission_ids':ids},format='json')
        assert response.status_code==200,response.data
    response=client.get(f'/api/workspaces/{w.slug}/organization/access-log/')
    assert response.status_code==200,response.data
    events=[e for e in response.data['results'] if e['subject']['id']==str(role.id)]
    assert len(events)==3
    latest,removed,added=events
    assert latest['actor']['id']==str(admin.id) and latest['before_known']
    assert 'Issue.ViewAll' in latest['after']['permissions'] and 'Issue.ViewAll' not in latest['before']['permissions']
    assert 'Issue.ViewAll' in removed['before']['permissions'] and 'Issue.ViewAll' not in removed['after']['permissions']
    assert str(user.id) in latest['after']['users']
    stored=APIActivityLog.objects.get(pk=latest['id'])
    assert stored.created_by_id==admin.id
    assert 'password' not in stored.body and 'headers' not in latest


def test_direct_access_hard_delete_keeps_its_subject_and_before_snapshot(org):
    w,admin,user=org['workspace'],org['admin'],org['employee']
    client=client_for(admin)
    permission=OrganizationPermission.objects.get(workspace=w,code='Issue.ViewAll')
    base=f'/api/workspaces/{w.slug}/organization/users/{user.id}/exceptions/'
    created=client.post(base,{'permission':str(permission.id),'effect':'DENY'},format='json')
    assert created.status_code==201,created.data
    identifier=created.data['id']
    assert client.delete(base+f'{identifier}/').status_code==204
    events=client.get(f'/api/workspaces/{w.slug}/organization/access-log/').data['results']
    event=next(e for e in events if e['action']=='user.exception_remove')
    assert event['subject']['id']==str(identifier)
    assert event['before']['user_id']==str(user.id) and event['before']['effect']=='DENY'
    assert event['after'] is None


def test_audit_is_scoped_read_only_and_omits_password_events(org):
    w=org['workspace'];path=f'/api/workspaces/{w.slug}/organization/access-log/'
    assert client_for(org['employee']).get(path).status_code==403
    assert client_for(org['admin']).post(path,{},format='json').status_code==405
    request=APIRequestFactory().post('/qa');request.user=org['admin']
    audit_access(request,w,'user.password_reset',org['employee'].id)
    assert not client_for(org['admin']).get(path).data['results']
    APIActivityLog.objects.create(token_identifier='crm:foreign:actor',path='/qa',method='PATCH',response_code=200,body=json.dumps({'action':'user.roles','object_id':str(org['employee'].id)}))
    assert not client_for(org['admin']).get(path).data['results']


def test_failed_mutation_does_not_log_success_and_audit_paginates_without_duplicates(org):
    w=org['workspace'];client=client_for(org['admin']);base=f'/api/workspaces/{w.slug}/organization/'
    role=OrganizationRole.objects.create(workspace=w,name='Paging')
    before=APIActivityLog.objects.count()
    assert client.patch(base+f'roles/{role.id}/',{'permission_ids':['bad']},format='json').status_code==400
    assert APIActivityLog.objects.count()==before
    request=APIRequestFactory().patch('/qa');request.user=org['admin']
    for _ in range(52): audit_access(request,w,'user.roles',org['employee'].id,changes={'role_ids':[]})
    first=client.get(base+'access-log/').data
    assert len(first['results'])==50 and first['next_cursor']
    second=client.get(base+'access-log/',{'before':first['next_cursor']}).data
    assert len(second['results'])==2
    assert not {e['id'] for e in first['results']}.intersection(e['id'] for e in second['results'])
    assert client.get(base+'access-log/',{'before':'bad'}).status_code==400


@pytest.mark.django_db(transaction=True)
def test_notification_and_index_migration_preserves_existing_preferences_and_audit(create_user):
    import importlib
    from django.apps import apps
    from django.db import connection
    from django.db.migrations.state import ProjectState
    preference,_=UserNotificationPreference.objects.get_or_create(user=create_user,workspace=None,project=None)
    UserNotificationPreference.objects.filter(pk=preference.pk).update(comment=False)
    record=APIActivityLog.objects.create(token_identifier='migration-qa',path='/qa',method='GET',response_code=200)
    state=ProjectState.from_apps(apps)
    migration=importlib.import_module('plane.db.migrations.0187_notification_controls_and_audit_indexes')
    with connection.schema_editor() as editor:
        for field in ('crm_security','crm_team'):
            editor.remove_field(UserNotificationPreference,UserNotificationPreference._meta.get_field(field))
            state.remove_field('db','usernotificationpreference',field)
        for index in APIActivityLog._meta.indexes:
            editor.remove_index(APIActivityLog,index)
            state.remove_index('db','apiactivitylog',index.name)
    for operation in migration.Migration.operations:
        after=state.clone();operation.state_forwards('db',after)
        with connection.schema_editor() as editor: operation.database_forwards('db',editor,state,after)
        state=after
    preference.refresh_from_db()
    assert not preference.comment and preference.crm_team and preference.crm_security
    assert APIActivityLog.objects.filter(pk=record.pk).exists()
    with connection.cursor() as cursor:
        cursor.execute('UPDATE user_notification_preferences SET crm_security=DEFAULT, crm_team=DEFAULT WHERE id=%s RETURNING crm_security, crm_team',[preference.pk])
        assert cursor.fetchone()==(True,True)
