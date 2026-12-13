"""Organization-derived ticket authority, atomic referrals and customized phone forms."""
from copy import deepcopy
from datetime import timedelta

import pytest
from django.utils import timezone

from plane.app.services import ticket_core as core
from plane.app.services.access_control import get_effective_permissions
from plane.app.services.entity_schema import effective_layout
from plane.app.services.pwa_installation import PROMPT_KEY
from plane.app.serializers.user import ProfileSerializer
from plane.db.models import (
    EntityRecord, EntityRelation, EntityType, FieldDefinition, FormLayout,
    Issue, IssueAssignee, IssueType, Profile, Project, ProjectMember, SupportActivity,
    TicketRoutingDecision,
)
from .test_ticket_five import org, ticket, client_for
from .test_entity_engine import engine, make_entity, create_record

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def path(org, suffix):
    return f'/api/workspaces/{org["workspace"].slug}/{suffix}'


def project_for(org, *users):
    project = Project.objects.create(workspace=org['workspace'], name='Scoped project', identifier='UMG')
    for user in users:
        ProjectMember.objects.create(workspace=org['workspace'], project=project, member=user, role=15)
    return project


def test_unit_manager_can_manage_other_receivers_in_their_own_project(org):
    project = project_for(org, org['manager'], org['outsider'], org['employee'])
    issue = ticket(org, org['outsider'], creator=org['outsider'], project=project)
    client = client_for(org['manager'])
    response = client.get(path(org, f'tickets/{issue.id}/core/'))
    assert response.status_code == 200, response.data
    assert response.data['can']['refer']
    assert response.data['can']['refer_with_deadline']
    assert str(org['outsider'].id) not in response.data['referral_targets']
    result = core.refer(org['workspace'], org['manager'], issue.id, {'user_id':str(org['employee'].id)})
    assert result.assigned_user_id == org['employee'].id
    assert IssueAssignee.objects.filter(issue=issue, assignee=org['employee']).exists()


def test_manager_derived_permissions_and_membership_are_revoked_immediately(org):
    codes = get_effective_permissions(org['manager'], org['workspace'])['permissions']
    assert {'Issue.Edit','Issue.Status.Edit','Routing.Route','Ticket.TargetSet'} <= set(codes)
    project = project_for(org, org['manager'], org['outsider'])
    issue = ticket(org, org['outsider'], creator=org['outsider'], project=project)
    assert core.is_owner(issue, org['manager'])
    ProjectMember.objects.filter(project=project, member=org['manager']).update(is_active=False)
    assert not core.is_owner(issue, org['manager'])
    org['team'].manager = None
    org['team'].save()
    assert 'Routing.Route' not in get_effective_permissions(org['manager'], org['workspace'])['permissions']


def test_manager_may_refer_team_tickets_but_not_unrelated_tickets(org):
    team = ticket(org, org['employee'])
    assert core.is_owner(team, org['manager'])
    unrelated = ticket(org, org['outsider'], creator=org['outsider'])
    response = client_for(org['manager']).post(path(org, f'tickets/{unrelated.id}/refer/'), {'user_id':str(org['employee'].id)}, format='json')
    assert response.status_code in {403,404}, response.data
    assert IssueAssignee.objects.filter(issue=unrelated, assignee=org['outsider']).exists()


def test_combined_referral_is_atomic_prefills_budget_and_enforces_project_membership(org):
    project = project_for(org, org['manager'], org['employee'], org['colleague'])
    issue = ticket(org, org['employee'], project=project, target_minutes=1500)
    client = client_for(org['manager'])
    response = client.get(path(org, f'tickets/{issue.id}/core/'))
    assert response.data['deadline']['target_minutes'] == 1500
    for target, minutes in [(org['outsider'], 3000), (org['employee'], 3000), (org['colleague'], -1)]:
        response = client.post(path(org, f'tickets/{issue.id}/refer/'), {'user_id':str(target.id),'set_deadline':True,'target_minutes':minutes}, format='json')
        assert response.status_code == 400, response.data
        issue.refresh_from_db()
        assert issue.target_minutes == 1500
        assert IssueAssignee.objects.filter(issue=issue,assignee=org['employee']).exists()
    response = client.post(path(org, f'tickets/{issue.id}/refer/'), {'user_id':str(org['colleague'].id),'set_deadline':True,'target_minutes':3000}, format='json')
    assert response.status_code in {200,201}, response.data
    issue.refresh_from_db()
    assert issue.target_minutes == 3000 and issue.target_calendar['mode'] == 'elapsed'
    assert IssueAssignee.objects.filter(issue=issue,assignee=org['colleague']).exists()


def test_regular_receiver_cannot_sneak_in_deadline_changes(org):
    issue = ticket(org, org['employee'], target_minutes=1440)
    response = client_for(org['employee']).post(path(org, f'tickets/{issue.id}/refer/'), {'user_id':str(org['colleague'].id),'set_deadline':True,'target_minutes':2880}, format='json')
    assert response.status_code == 403, response.data
    issue.refresh_from_db()
    assert issue.target_minutes == 1440
    assert IssueAssignee.objects.filter(issue=issue, assignee=org['employee']).exists()


def test_manager_edits_and_changes_status_of_team_ticket_through_published_form(org):
    endpoint = path(org, 'engine/entities/ticket/records/')
    response = client_for(org['admin']).post(endpoint, {'subtype':'ticket-other','values':{'title':'Team ticket','ticket_assignees':[str(org['employee'].id)]}},format='json')
    assert response.status_code == 201, response.data
    issue = Issue.objects.get(pk=response.data['id'])
    client = client_for(org['manager'])
    status = core.status_payload(issue, org['manager'])
    assert status['can_change']
    row = client.get(endpoint+str(issue.id)+'/')
    assert row.status_code == 200, row.data
    changed = client.patch(endpoint+str(issue.id)+'/', {'revision':row.data['revision'],'values':{'title':'Edited by unit manager',status['field']:'in_progress'}},format='json')
    assert changed.status_code == 200, changed.data
    issue.refresh_from_db()
    assert issue.name == 'Edited by unit manager' and issue.status == 'in_progress'


def test_combined_deadline_referral_can_send_to_production_atomically(org):
    org['team'].title = 'تولید'
    org['team'].save()
    issue = ticket(org,org['outsider'],creator=org['outsider'])
    # Membership in a manager's project grants ticket authority even when its
    # current receiver is outside their unit.
    project = project_for(org, org['manager'],org['employee'],org['outsider'])
    Issue.objects.filter(pk=issue.pk).update(project=project)
    client = client_for(org['manager'])
    endpoint = path(org,f'tickets/{issue.id}/refer/')
    failed = client.post(endpoint, {'user_id':str(org['employee'].id)},format='json')
    assert failed.status_code == 400, failed.data
    response = client.post(endpoint, {'user_id':str(org['employee'].id),'set_deadline':True,'target_minutes':1560},format='json')
    assert response.status_code in {200,201}, response.data
    issue.refresh_from_db()
    assert issue.target_minutes == 1560
    assert IssueAssignee.objects.filter(issue=issue,assignee=org['employee']).exists()


def test_each_custom_ticket_type_can_be_created_by_regular_user_with_selected_receiver(org):
    root = EntityType.objects.get(workspace=org['workspace'],code='ticket')
    layout = {'independent':True,'columns':3,'sections':[{'id':'custom','columns':3,'bindings':[{'field':'title','source':'name','required':True},{'field':'ticket_assignees','source':'assignee_ids'}]}]}
    for subtype in root.subtypes.filter(is_active=True).exclude(code='ticket-phone'):
        publish(client_for(org['admin']),org['workspace'],subtype,deepcopy(layout))
        response = client_for(org['employee']).post(path(org,'engine/entities/ticket/records/'), {'subtype':subtype.code,'values':{'title':subtype.title,'ticket_assignees':[str(org['colleague'].id)]}},format='json')
        assert response.status_code == 201, (subtype.code,response.data)
        assert IssueAssignee.objects.filter(issue_id=response.data['id'],assignee=org['colleague']).exists()


def test_combined_referral_preserves_existing_clock_when_prefilled_budget_is_unchanged(org):
    issue = ticket(org,org['employee'],target_minutes=4320,status='in_progress')
    start = timezone.now()-timedelta(hours=1)
    target = start+timedelta(days=3)
    Issue.objects.filter(pk=issue.pk).update(target_started_at=start,target_anchor_at=start,target_at=target,target_anchor_minutes=4320,target_calendar={'mode':'elapsed','total':4320})
    core.refer(org['workspace'],org['manager'],issue.pk,{'user_id':str(org['colleague'].id),'set_deadline':True,'target_minutes':4320})
    issue.refresh_from_db()
    assert issue.target_started_at == start and issue.target_anchor_at == start and issue.target_at == target
    core.refer(org['workspace'],org['manager'],issue.pk,{'user_id':str(org['employee'].id),'set_deadline':True,'target_minutes':5760})
    issue.refresh_from_db()
    assert issue.target_started_at == start and issue.target_at == target+timedelta(days=1)


def test_unit_manager_can_replace_pending_referral_without_receiver_cooperation(org):
    issue = ticket(org,org['employee'])
    pending = TicketRoutingDecision.objects.create(issue=issue,outcome='referred',assigned_user=org['employee'],referred_by=org['colleague'],method='manual',response='pending')
    result = core.refer(org['workspace'],org['manager'],issue.pk,{'user_id':str(org['colleague'].id)})
    pending.refresh_from_db()
    assert pending.response == TicketRoutingDecision.Response.FORWARDED
    assert result.assigned_user_id == org['colleague'].id


def test_editing_historical_phone_ticket_does_not_require_fabricating_old_call_times(org):
    native_type = IssueType.objects.get(workspace=org['workspace'],external_id='ticket-phone')
    issue = ticket(org,org['employee'],type=native_type)
    row = EntityRecord.objects.get(source_id=issue.pk)
    response = client_for(org['employee']).patch(path(org,f'engine/entities/ticket/records/{issue.id}/'), {'revision':row.revision,'values':{'title':'Historical call updated'}},format='json')
    assert response.status_code == 200,response.data
    issue.refresh_from_db()
    assert issue.name == 'Historical call updated'
    assert not SupportActivity.objects.filter(issue=issue).exists()


def test_install_prompt_is_once_per_account_across_clients_and_theme_edits(org):
    endpoint = '/api/users/me/pwa-install-prompt/'
    first = client_for(org['employee']).post(endpoint, {}, format='json')
    assert first.status_code == 200 and first.data == {'show':True}
    assert first['Cache-Control'] == 'private, no-store'
    assert client_for(org['employee']).post(endpoint, {}, format='json').data == {'show':False}
    profile = Profile.objects.get(user=org['employee'])
    seen = profile.theme[PROMPT_KEY]
    serializer = ProfileSerializer(profile, data={'theme':{'theme':'dark'}}, partial=True)
    assert serializer.is_valid(), serializer.errors
    serializer.save()
    profile.refresh_from_db()
    assert profile.theme[PROMPT_KEY] == seen and profile.theme['theme'] == 'dark'
    assert client_for(org['employee']).post(endpoint, {}, format='json').data == {'show':False}
    assert client_for(org['colleague']).post(endpoint, {}, format='json').data == {'show':True}
    from rest_framework.test import APIClient
    assert APIClient().post(endpoint, {}, format='json').status_code in {401,403}


def publish(client, workspace, subtype, layout):
    form = FormLayout.objects.get(entity=subtype)
    endpoint = f'/api/workspaces/{workspace.slug}/engine/forms/{subtype.code}/'
    response = client.put(endpoint, {'revision':form.revision,'draft':layout},format='json')
    assert response.status_code == 200, response.data
    result = client.post(endpoint, {'revision':response.data['revision']},format='json')
    assert result.status_code == 200, result.data


def test_every_nonphone_type_creates_after_custom_form_edits(engine):
    workspace, actor, client = engine
    root = EntityType.objects.get(workspace=workspace, code='ticket')
    base = FormLayout.objects.get(entity=root).published.schema
    title = next(deepcopy(binding) for section in base['sections'] for binding in section['bindings'] if binding.get('source')=='name')
    for index, subtype in enumerate(root.subtypes.filter(is_active=True).exclude(code='ticket-phone')):
        layout = {'independent':True,'columns':index%3+1,'sections':[{'id':'custom','columns':index%3+1,'bindings':[title]}]}
        publish(client, workspace, subtype, layout)
        response = client.post(f'/api/workspaces/{workspace.slug}/engine/entities/ticket/records/', {'subtype':subtype.code,'values':{title['field']:f'Custom {subtype.code}'}},format='json')
        assert response.status_code == 201, (subtype.code,response.data)
        assert Issue.objects.get(pk=response.data['id']).type.external_id == subtype.code


def test_real_phone_activity_uses_one_custom_form_and_no_recipient_or_deadline(engine):
    workspace, actor, client = engine
    root = EntityType.objects.get(workspace=workspace, code='ticket')
    subtype = EntityType.objects.get(workspace=workspace, code='ticket-phone')
    customer, _ = make_entity(engine, code='customers')
    customer_row = create_record(engine, customer, {'title':'Phone customer'})
    forward = FieldDefinition.objects.create(workspace=workspace, code='phone_customer', title='Customer', kind='relation', relation_entity=customer, config={'multiple':False})
    reverse = FieldDefinition.objects.create(workspace=workspace, code='customer_calls', title='Calls', kind='relation', relation_entity=root, config={'multiple':True})
    relation = EntityRelation.objects.create(left_entity=root, right_entity=customer, left_field=forward, right_field=reverse, kind='many_to_one')
    forward.config = {**forward.config,'relation_id':str(relation.id)}
    forward.save()
    reverse.config = {**reverse.config,'relation_id':str(relation.id)}
    reverse.save()
    layout = {'independent':True,'columns':2,'sections':[{'id':'custom','columns':2,'bindings':[{'field':'title','source':'name','required':True},{'field':forward.code}]}]}
    # Removing optional inputs and the date from the designer must not hide a
    # required server-only interval input from the actual creation form.
    publish(client, workspace, subtype, layout)
    effective = effective_layout(root, subtype)
    assert {'ticket_phone_date','ticket_phone_from','ticket_phone_to'} <= {b['field'] for s in effective['sections'] for b in s['bindings']}
    assert len([b for s in effective['sections'] for b in s['bindings'] if b['field']=='title']) == 1
    data = {'subtype':'ticket-phone','values':{'title':'Real phone call',forward.code:customer_row['id'],'ticket_phone_date':'2026-01-03','ticket_phone_from':'09:15','ticket_phone_to':'10:05'}}
    endpoint = f'/api/workspaces/{workspace.slug}/engine/entities/ticket/records/'
    result = client.post(endpoint, data, format='json')
    assert result.status_code == 201, result.data
    issue = Issue.objects.get(pk=result.data['id'])
    activity = SupportActivity.objects.get(issue=issue)
    assert activity.supporter_id == actor.id and str(activity.customer_id) == customer_row['id']
    assert activity.duration_minutes == 50 and activity.confirmed_at
    assert issue.status == 'done' and issue.target_minutes is None
    assert not IssueAssignee.objects.filter(issue=issue).exists()
    count = Issue.objects.count()
    assert client.post(endpoint, data, format='json').status_code == 400  # Actual interval overlap.
    assert Issue.objects.count() == count
    data['values']['ticket_phone_to'] = '09:00'
    assert client.post(endpoint, data, format='json').status_code == 400
    assert Issue.objects.count() == count


def test_malformed_phone_layout_returns_validation_error_not_server_error(engine):
    workspace, _, client = engine
    subtype = EntityType.objects.get(workspace=workspace,code='ticket-phone')
    for sections in [None, [None], [{'id':'bad','bindings':None}], [{'id':'bad','bindings':[None]}]]:
        form = FormLayout.objects.get(entity=subtype)
        response = client.put(f'/api/workspaces/{workspace.slug}/engine/forms/{subtype.code}/', {'revision':form.revision,'draft':{'sections':sections}},format='json')
        assert response.status_code == 400, response.data
