"""Leave approval definitions select organization roles, never named users."""
from copy import deepcopy
import pytest
from plane.app.services import leave_requests as leave, workflow_engine as engine
from plane.db.models import OrganizationRole, UserOrganizationRole, WorkflowInstance
from .test_leave_requests import (
    org, private_storage, active_template, give_signature, publish_route, submitted, wf_act, client_for,
)

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def configured_graph(org):
    graph = leave.LeaveRequestSource().default_graph(None)
    role = OrganizationRole.objects.get(workspace=org['workspace'], name='role-manager')
    next(step for step in graph['steps'] if step['type'] == 'approval')['assignee'] = {'type': 'role', 'role_id': str(role.pk)}
    return graph, role


@pytest.mark.parametrize('kind', ['user', 'direct_manager', 'upper_manager', 'record_field', 'subject', 'none'])
def test_create_save_validate_and_publish_reject_person_based_leave_approval(org, kind):
    workspace, client = org['workspace'], client_for(org['admin'])
    base = f'/api/workspaces/{workspace.slug}/workflows/'
    graph, _ = configured_graph(org)
    bad = deepcopy(graph)
    next(step for step in bad['steps'] if step['type'] == 'approval')['assignee'] = {
        'type': kind, 'user_id': str(org['manager'].pk), 'field': 'requester',
    }
    created = client.post(base + 'definitions/', {'entity': 'leave_request', 'title': 'Role route', 'graph': bad}, format='json')
    assert created.status_code == 400, created.data
    good = client.post(base + 'definitions/', {'entity': 'leave_request', 'title': 'Role route', 'graph': graph}, format='json')
    assert good.status_code == 201, good.data
    version_id = good.data['versions'][0]['id']
    saved = client.put(base + f'versions/{version_id}/', {'graph': bad}, format='json')
    assert saved.status_code == 400, saved.data
    checked = client.post(base + f'versions/{version_id}/validate/', {'graph': bad}, format='json')
    assert checked.status_code == 200 and not checked.data['valid']
    # A legacy/imported draft cannot bypass publication checks.
    from plane.db.models import WorkflowVersion
    WorkflowVersion.objects.filter(pk=version_id).update(graph=bad)
    assert client.post(base + f'versions/{version_id}/publish/', {}, format='json').status_code == 400


def test_role_route_has_live_membership_and_still_requires_manager_signature(org):
    graph, role = configured_graph(org)
    active_template(org)
    give_signature(org, org['employee'])
    give_signature(org, org['manager'])
    give_signature(org, org['other'])
    publish_route(org, graph)
    signed = submitted(org)
    instance = WorkflowInstance.objects.get(record_id=signed['id'])
    assert not engine.can_reassign(org['admin'], instance, engine.active_run(instance))
    old = UserOrganizationRole.objects.get(workspace=org['workspace'], user=org['manager'], role=role)
    old.is_active = False
    old.save(update_fields=['is_active'])
    assert wf_act(org['manager'], org['workspace'], signed['id'], 'approve', confirm_signature=True).status_code == 403
    UserOrganizationRole.objects.create(workspace=org['workspace'], user=org['other'], role=role)
    inbox = engine.inbox(org['other'], org['workspace'])
    assert str(instance.pk) in {row['instance_id'] for row in inbox['steps']}
    assert str(instance.pk) not in {row['instance_id'] for row in engine.inbox(org['manager'], org['workspace'])['steps']}
    assert wf_act(org['other'], org['workspace'], signed['id'], 'approve').status_code == 400
    assert wf_act(org['other'], org['workspace'], signed['id'], 'approve', confirm_signature=True).status_code == 200


def test_new_draft_removes_legacy_person_selection_without_rewriting_published_version(org):
    from plane.db.models import WorkflowDefinition, WorkflowVersion
    workspace = org['workspace']
    definition = WorkflowDefinition.objects.create(workspace=workspace, entity=leave.leave_entity(workspace), title='Legacy route')
    graph, _ = configured_graph(org)
    next(step for step in graph['steps'] if step['type'] == 'approval')['assignee'] = {'type': 'user', 'user_id': str(org['manager'].pk)}
    original = WorkflowVersion.objects.create(definition=definition, graph=graph, number=1, status='published')
    result = client_for(org['admin']).post(f'/api/workspaces/{workspace.slug}/workflows/definitions/{definition.pk}/versions/', {}, format='json')
    assert result.status_code == 201, result.data
    assert next(step for step in result.data['graph']['steps'] if step['type'] == 'approval')['assignee'] == {'type': 'role'}
    original.refresh_from_db()
    assert original.graph == graph


def test_leave_branch_can_select_requester_and_role_without_changing_role_assignment(org):
    graph, _ = configured_graph(org)
    requester_role = OrganizationRole.objects.get(workspace=org['workspace'], name='role-employee')
    graph['transitions'][0]['condition'] = {'op': 'and', 'rules': [
        {'field': 'requester', 'op': 'eq', 'value': str(org['employee'].pk)},
        {'field': '__requester_roles', 'op': 'contains', 'value': str(requester_role.pk)},
    ]}
    client = client_for(org['admin'])
    base = f'/api/workspaces/{org["workspace"].slug}/workflows/'
    result = client.post(base + 'definitions/',
        {'entity': 'leave_request', 'title': 'Named person branch', 'graph': graph}, format='json')
    assert result.status_code == 201, result.data
    version_id = result.data['versions'][0]['id']
    assert client.put(base + f'versions/{version_id}/', {'graph': graph}, format='json').status_code == 200
    checked = client.post(base + f'versions/{version_id}/validate/', {'graph': graph}, format='json')
    assert checked.status_code == 200 and checked.data['valid'], checked.data
    assert client.post(base + f'versions/{version_id}/publish/', {}, format='json').status_code == 200
    active_template(org)
    give_signature(org, org['employee'])
    give_signature(org, org['manager'])
    signed = submitted(org)
    instance = WorkflowInstance.objects.get(record_id=signed['id'])
    assert instance.current_step == 'manager'
    assert wf_act(org['manager'], org['workspace'], signed['id'], 'approve', confirm_signature=True).status_code == 200


@pytest.mark.parametrize('boundary_rule', [{'type': 'none'}, {'type': 'role', 'role_id': 'stale'}, {'type': 'user', 'user_id': 'stale'}])
def test_boundary_assignees_are_normalized_through_create_save_validate_simulate_and_publish(org, boundary_rule):
    graph, _ = configured_graph(org)
    original = deepcopy(graph)
    for step in graph['steps']:
        if step['type'] in {'start', 'end'}:
            step['assignee'] = boundary_rule
            step['target_minutes'] = 60
    client, workspace = client_for(org['admin']), org['workspace']
    base = f'/api/workspaces/{workspace.slug}/workflows/'
    created = client.post(base + 'definitions/', {'entity': 'leave_request', 'title': 'Boundary stages', 'graph': graph}, format='json')
    assert created.status_code == 201, created.data
    version = created.data['versions'][0]
    for step in version['graph']['steps']:
        if step['type'] in {'start', 'end'}:
            assert step['assignee'] == {'type': 'subject' if step['type'] == 'start' else 'none'}
            assert step['target_minutes'] is None
    endpoint = base + f'versions/{version["id"]}/'
    assert client.put(endpoint, {'graph': graph}, format='json').status_code == 200
    checked = client.post(endpoint + 'validate/', {'graph': graph}, format='json')
    assert checked.status_code == 200 and checked.data['valid'], checked.data
    simulated = client.post(endpoint + 'simulate/', {'graph': graph, 'subject': str(org['employee'].pk)}, format='json')
    assert simulated.status_code == 200, simulated.data
    assert not any(step['error'] for step in simulated.data['path']), simulated.data
    assert client.post(endpoint + 'publish/', {}, format='json').status_code == 200
    # Publication does not mutate the caller's payload or role approval selection.
    assert graph['steps'][1]['assignee'] == original['steps'][1]['assignee']


def test_leave_graph_cannot_enable_manual_person_referral(org):
    graph, _ = configured_graph(org)
    graph['transitions'][0]['kind'] = 'refer'
    result = client_for(org['admin']).post(f'/api/workspaces/{org["workspace"].slug}/workflows/definitions/',
        {'entity': 'leave_request', 'title': 'Manual person referral', 'graph': graph}, format='json')
    assert result.status_code == 400, result.data
