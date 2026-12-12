"""Admin ticket actions, production budgets and independent editable forms."""

from copy import deepcopy

import pytest
from rest_framework.exceptions import ValidationError

from plane.app.serializers.issue import IssueCreateSerializer
from plane.api.serializers.issue import IssueSerializer as PublicIssueSerializer
from plane.app.services.production_deadline import production_recipients, require_production_deadline
from plane.app.services.entity_schema import published_layout
from plane.db.models import (
    EntityType, FormLayout, Issue, IssueAssignee, OrganizationUnit, OrganizationUnitMember,
    TicketRoutingDecision, UserOrganizationRole, OrganizationRole,
    Project, ProjectMember,
)
from .test_ticket_five import org, ticket, client_for  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def unit_for(org, user=None):
    unit = OrganizationUnit.objects.create(workspace=org['workspace'], title='توسعه و تولید')
    OrganizationUnitMember.objects.create(unit=unit, user=user or org['employee'])
    return unit


@pytest.mark.parametrize('scope_kind', ['object', 'uuid', 'string_id', 'slug'])
def test_production_scope_includes_descendants_and_managers_but_not_inactive_members(org, scope_kind):
    unit = unit_for(org)
    child = OrganizationUnit.objects.create(workspace=org['workspace'], title='تیم نرم افزار', parent=unit, manager=org['manager'])
    OrganizationUnitMember.objects.create(unit=child, user=org['delegate'])
    OrganizationUnitMember.objects.create(unit=child, user=org['outsider'], is_active=False)
    workspace = org['workspace']
    scope = {'object': workspace, 'uuid': workspace.id, 'string_id': str(workspace.id), 'slug': workspace.slug}[scope_kind]
    ids = set(production_recipients(scope))
    assert ids == {org['employee'].id, org['manager'].id, org['delegate'].id}
    unit.is_active = False
    unit.save(update_fields=['is_active'])
    assert not production_recipients(org['workspace'])


@pytest.mark.parametrize('public', [False, True])
def test_app_and_public_serializers_enforce_production_deadline(org, public):
    unit_for(org)
    serializer_class = PublicIssueSerializer if public else IssueCreateSerializer
    project = Project.objects.create(workspace=org['workspace'], name='Budget project', identifier='BUDGET')
    for user in [org['employee'], org['colleague']]:
        ProjectMember.objects.create(workspace=org['workspace'], project=project, member=user, role=15)
    context = {'workspace_id': org['workspace'].id, 'project_id': project.id, 'actor_id': org['admin'].id}
    field = 'assignees' if public else 'assignee_ids'
    data = {'name': 'Production budget', field: [str(org['employee'].id)]}
    invalid = serializer_class(data=data, context=context)
    assert not invalid.is_valid()
    assert 'target_duration' in invalid.errors
    valid = serializer_class(data={**data, 'target_minutes': 180}, context=context)
    assert valid.is_valid(), valid.errors
    normal = serializer_class(data={**data, field: [str(org['colleague'].id)]}, context=context)
    # Public API requires project membership independently; the budget policy must not reject this person.
    normal.is_valid()
    assert 'target_duration' not in normal.errors


@pytest.mark.parametrize('minutes', [None, 0])
def test_engine_creation_requires_positive_duration_for_production(org, minutes):
    unit_for(org)
    client = client_for(org['admin'])
    url = f"/api/workspaces/{org['workspace'].slug}/engine/entities/ticket/records/"
    before = Issue.objects.count()
    data = {'values': {'title': 'Budget required', 'ticket_assignees': [str(org['employee'].id)]}}
    if minutes == 0:
        data['target_duration'] = {'days': 0, 'hours': 0}
    response = client.post(url, data, format='json')
    assert response.status_code == 400, response.data
    assert 'target_duration' in response.data
    assert Issue.objects.count() == before
    valid = client.post(url, {**data, 'target_duration': {'days': 2, 'hours': 3}}, format='json')
    assert valid.status_code == 201, valid.data
    assert Issue.objects.get(id=valid.data['id']).target_minutes == 51 * 60


def test_referral_rejects_production_without_budget_without_changing_recipient(org):
    unit_for(org, org['delegate'])
    issue = ticket(org, org['employee'])
    url = f"/api/workspaces/{org['workspace'].slug}/tickets/{issue.id}/refer/"
    client = client_for(org['employee'])
    response = client.post(url, {'user_id': str(org['delegate'].id)}, format='json')
    assert response.status_code == 400, response.data
    assert 'target_duration' in response.data
    assert list(IssueAssignee.objects.filter(issue=issue).values_list('assignee_id', flat=True)) == [org['employee'].id]
    assert not TicketRoutingDecision.objects.filter(issue=issue).exists()
    issue.target_minutes = 60
    issue.save(update_fields=['target_minutes'])
    response = client.post(url, {'user_id': str(org['delegate'].id)}, format='json')
    assert response.status_code == 201, response.data


def test_every_system_admin_can_edit_and_refer_an_unrelated_ticket(org):
    admin_role = OrganizationRole.objects.get(workspace=org['workspace'], system_key='admin')
    UserOrganizationRole.objects.get_or_create(workspace=org['workspace'], user=org['outsider'], role=admin_role)
    issue = ticket(org, org['employee'])
    for user in [org['admin'], org['outsider']]:
        client = client_for(user)
        url = f"/api/workspaces/{org['workspace'].slug}/tickets/{issue.id}/core/"
        card = client.get(url)
        assert card.status_code == 200, card.data
        assert card.data['can']['refer'] and not card.data['read_only']
        record_url = f"/api/workspaces/{org['workspace'].slug}/engine/entities/ticket/records/{issue.id}/"
        row = client.get(record_url)
        assert row.status_code == 200 and row.data['can_edit'], row.data
        edited = client.patch(record_url, {'revision': row.data['revision'], 'values': {'title': f'Edited by {user.id}'}}, format='json')
        assert edited.status_code == 200, edited.data
        referred = client.post(f"/api/workspaces/{org['workspace'].slug}/tickets/{issue.id}/refer/", {'user_id': str(org['delegate'].id)}, format='json')
        assert referred.status_code == 201, referred.data


def test_admin_can_replace_a_legacy_pending_referral(org):
    issue = ticket(org, org['employee'])
    pending = TicketRoutingDecision.objects.create(
        issue=issue, assigned_user=org['employee'], referred_by=org['colleague'],
        outcome='referred', response='pending', method='manual',
    )
    client = client_for(org['admin'])
    base = f"/api/workspaces/{org['workspace'].slug}/tickets/{issue.id}/"
    assert client.get(base + 'core/').data['can']['replace_referral']
    response = client.post(base + 'refer/', {'user_id': str(org['delegate'].id)}, format='json')
    assert response.status_code == 201, response.data
    pending.refresh_from_db()
    assert pending.response == 'forwarded'
    assert IssueAssignee.objects.filter(issue=issue, assignee=org['delegate']).exists()


def test_independent_administrative_form_can_remove_project_and_keep_recipient(org):
    workspace = org['workspace']
    root = EntityType.objects.get(workspace=workspace, code='ticket')
    subtype = EntityType.objects.get(workspace=workspace, code='ticket-administrative')
    form = FormLayout.objects.get(entity=subtype)
    draft = {**deepcopy(published_layout(root)), 'independent': True}
    for section in draft['sections']:
        section['bindings'] = [binding for binding in section['bindings'] if binding['field'] not in {'project', 'priority'}]
        for binding in section['bindings']:
            if binding['field'] == 'rich_description':
                binding['title'] = 'Administrative details'
    url = f'/api/workspaces/{workspace.slug}/engine/forms/{subtype.code}/'
    client = client_for(org['admin'])
    saved = client.put(url, {'draft': draft, 'revision': form.revision}, format='json')
    assert saved.status_code == 200, saved.data
    applied = client.post(url, {'revision': saved.data['revision']}, format='json')
    assert applied.status_code == 200, applied.data
    schema = client.get(f'/api/workspaces/{workspace.slug}/engine/entities/ticket/schema/', {'subtype': subtype.code})
    assert schema.status_code == 200, schema.data
    fields = {field['code']: field for field in schema.data['fields']}
    assert 'project' not in fields and 'priority' not in fields
    assert fields['rich_description']['title'] == 'Administrative details'
    assert 'ticket_assignees' in fields
    form.refresh_from_db()
    restored = client.put(url, {'draft': {**draft, 'columns': 3}, 'revision': form.revision}, format='json')
    assert restored.status_code == 200, restored.data
