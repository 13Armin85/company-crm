"""Leave stages support explicit members and organization roles."""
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


@pytest.mark.parametrize('kind', ['direct_manager', 'upper_manager', 'record_field', 'subject', 'none'])
def test_create_save_validate_and_publish_reject_unsupported_leave_assignment(org, kind):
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


def test_new_draft_preserves_named_person_selection_without_rewriting_published_version(org):
    from plane.db.models import WorkflowDefinition, WorkflowVersion
    workspace = org['workspace']
    definition = WorkflowDefinition.objects.create(workspace=workspace, entity=leave.leave_entity(workspace), title='Legacy route')
    graph, _ = configured_graph(org)
    next(step for step in graph['steps'] if step['type'] == 'approval')['assignee'] = {'type': 'user', 'user_id': str(org['manager'].pk)}
    original = WorkflowVersion.objects.create(definition=definition, graph=graph, number=1, status='published')
    result = client_for(org['admin']).post(f'/api/workspaces/{workspace.slug}/workflows/definitions/{definition.pk}/versions/', {}, format='json')
    assert result.status_code == 201, result.data
    assert next(step for step in result.data['graph']['steps'] if step['type'] == 'approval')['assignee'] == {'type': 'user', 'user_id': str(org['manager'].pk)}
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


@pytest.mark.parametrize('assignment', ['user', 'role'])
@pytest.mark.parametrize('decision', ['approve', 'reject', 'return'])
@pytest.mark.parametrize('mode', ['daily', 'hourly'])
def test_leave_member_or_role_route_create_save_publish_and_signed_decisions(org, assignment, decision, mode):
    from .test_leave_requests import daily, hourly, SAT, detail, sign, base as leave_base
    graph, role = configured_graph(org)
    target = org['other'] if assignment == 'user' else org['manager']
    review = next(step for step in graph['steps'] if step['type'] == 'approval')
    review['assignee'] = {'type': 'user', 'user_id': str(target.pk)} if assignment == 'user' else {'type': 'role', 'role_id': str(role.pk)}
    client, workspace = client_for(org['admin']), org['workspace']
    base = f'/api/workspaces/{workspace.slug}/workflows/'
    created = client.post(base + 'definitions/', {'entity': 'leave_request', 'title': 'Member or role', 'graph': graph}, format='json')
    assert created.status_code == 201, created.data
    version_id = created.data['versions'][0]['id']
    endpoint = base + f'versions/{version_id}/'
    assert client.put(endpoint, {'graph': graph}, format='json').status_code == 200
    checked = client.post(endpoint + 'validate/', {'graph': graph}, format='json')
    assert checked.status_code == 200 and checked.data['valid'], checked.data
    simulated = client.post(endpoint + 'simulate/', {'graph': graph, 'subject': str(org['employee'].pk)}, format='json')
    assert simulated.status_code == 200 and not any(row['error'] for row in simulated.data['path']), simulated.data
    assert client.post(endpoint + 'publish/', {}, format='json').status_code == 200
    active_template(org)
    give_signature(org, org['employee'])
    give_signature(org, target)
    signed = submitted(org, daily(SAT) if mode == 'daily' else hourly(SAT, '09:00', '10:00'))
    instance = WorkflowInstance.objects.get(record_id=signed['id'])
    run = engine.active_run(instance)
    if assignment == 'user':
        assert run.assignee_id == target.pk and not run.candidate_ids
        assert wf_act(org['manager'], workspace, signed['id'], decision, reason='not assigned', confirm_signature=True).status_code == 403
    assert detail(target, workspace, signed).status_code == 200
    assert str(instance.pk) in {row['instance_id'] for row in engine.inbox(target, workspace)['steps']}
    if decision == 'approve':
        assert wf_act(target, workspace, signed['id'], decision).status_code == 400
    result = wf_act(target, workspace, signed['id'], decision, reason='decision reason', confirm_signature=True)
    assert result.status_code == 200, result.data
    if decision == 'return':
        # The same named-user/role route works again after correction and re-signing.
        current = detail(org['employee'], workspace, signed).data
        fresh = client_for(org['employee']).post(leave_base(workspace, f'requests/{signed["id"]}/new-version/'),
            {'revision': current['revision']}, format='json')
        assert fresh.status_code == 200, fresh.data
        assert sign(org['employee'], workspace, signed['id']).status_code == 200
        assert wf_act(target, workspace, signed['id'], 'approve', confirm_signature=True).status_code == 200


def test_mixed_user_and_role_stages_reach_each_assignee_and_keep_all_steps(org):
    graph, role = configured_graph(org)
    first = {'code': 'work', 'title': 'بررسی اولیه', 'type': 'normal', 'status_code': 'pending',
             'assignee': {'type': 'user', 'user_id': str(org['other'].pk)}}
    final = {'code': 'final', 'title': 'تأیید نهایی', 'type': 'approval', 'status_code': 'pending',
             'assignee': {'type': 'user', 'user_id': str(org['upper'].pk)}}
    graph['steps'][1:1] = [first]
    graph['steps'].insert(3, final)
    graph['transitions'][0]['to'] = 'work'
    graph['transitions'][1]['to'] = 'final'
    graph['transitions'].extend([
        {'code': 'reviewed', 'from': 'work', 'to': 'manager', 'kind': 'advance', 'label': 'ادامه'},
        {'code': 'final_approve', 'from': 'final', 'to': 'approved', 'kind': 'approve', 'label': 'تأیید نهایی'},
    ])
    active_template(org)
    for name in ('employee', 'other', 'manager', 'upper'):
        give_signature(org, org[name])
    publish_route(org, graph)
    signed = submitted(org)
    instance = WorkflowInstance.objects.get(record_id=signed['id'])
    assert instance.current_step == 'work'
    assert wf_act(org['other'], org['workspace'], signed['id'], 'reviewed').status_code == 200
    assert wf_act(org['manager'], org['workspace'], signed['id'], 'approve', confirm_signature=True).status_code == 200
    assert wf_act(org['upper'], org['workspace'], signed['id'], 'final_approve', confirm_signature=True).status_code == 200
    instance.refresh_from_db()
    assert instance.status == 'completed'
    assert len(instance.version.graph['steps']) == len(graph['steps'])


@pytest.mark.parametrize('value', ['missing', 'malformed', 'inactive', 'foreign'])
def test_publish_rejects_invalid_named_members_without_a_server_error(org, value):
    from uuid import uuid4
    from plane.db.models import WorkflowDefinition, WorkflowVersion, User
    graph, _ = configured_graph(org)
    target = org['other']
    selected = str(target.pk)
    if value == 'missing': selected = str(uuid4())
    elif value == 'malformed': selected = 'not-a-uuid'
    elif value == 'inactive':
        target.is_active = False
        target.save(update_fields=['is_active'])
    else:
        selected = str(User.objects.create_user(email='foreign-leave@example.test', username='foreign-leave').pk)
    graph['steps'][1]['assignee'] = {'type': 'user', 'user_id': selected}
    definition = WorkflowDefinition.objects.create(workspace=org['workspace'], entity=leave.leave_entity(org['workspace']), title='Invalid member')
    version = WorkflowVersion.objects.create(definition=definition, graph=graph, number=1)
    response = client_for(org['admin']).post(f'/api/workspaces/{org["workspace"].slug}/workflows/versions/{version.pk}/publish/', {}, format='json')
    assert response.status_code == 400, response.data


@pytest.mark.parametrize('code', ['Approval1', 'review', 'custom_case'])
def test_duplicate_step_codes_are_reported_once_and_cannot_overwrite_a_valid_draft(org, code):
    from plane.db.models import WorkflowVersion
    graph, _ = configured_graph(org)
    client, workspace = client_for(org['admin']), org['workspace']
    base = f'/api/workspaces/{workspace.slug}/workflows/'
    created = client.post(base + 'definitions/', {'entity': 'leave_request', 'title': 'Draft identity', 'graph': graph}, format='json')
    assert created.status_code == 201, created.data
    version_id = created.data['versions'][0]['id']
    previous = WorkflowVersion.objects.get(pk=version_id).graph
    broken = deepcopy(graph)
    for step in broken['steps'][:3]:
        step['code'] = code
    checked = client.post(base + f'versions/{version_id}/validate/', {'graph': broken}, format='json')
    assert checked.status_code == 200 and not checked.data['valid'], checked.data
    duplicates = [issue for issue in checked.data['issues'] if 'تکراری' in issue['message']]
    assert len(duplicates) == 1
    saved = client.put(base + f'versions/{version_id}/', {'graph': broken}, format='json')
    assert saved.status_code == 400, saved.data
    assert WorkflowVersion.objects.get(pk=version_id).graph == previous
