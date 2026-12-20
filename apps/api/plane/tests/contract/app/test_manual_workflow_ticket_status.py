from copy import deepcopy

import pytest
from plane.db.models import EntityRecord, Issue, IssueAssignee, State, WorkflowDecision
from plane.utils.work_statuses import WORK_STATUSES
from .test_ticket_five import client_for, org as org
from .test_workflow_ticket_operations import configured

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def update(org, issue, actor, value, transport):
    prefix=f'/api/workspaces/{org["workspace"].slug}/'
    client=client_for(actor)
    if transport == 'bulk':
        code = next(code for code, _, _ in WORK_STATUSES if code == value) if not issue.project_id else next(code for code, title, _ in WORK_STATUSES if title == State.objects.get(pk=value).name)
        return client.post(prefix+'tickets/bulk/',{'ids':[str(issue.pk)],'action':'status','status':code},format='json')
    if transport == 'native':
        path=f'projects/{issue.project_id}/issues/{issue.pk}/' if issue.project_id else f'tasks/{issue.pk}/'
        return client.patch(prefix+path,{'state_id' if issue.project_id else 'status':value},format='json')
    row=EntityRecord.objects.get(source_id=issue.pk)
    return client.patch(prefix+f'engine/entities/ticket/records/{issue.pk}/',{'revision':row.revision,'values':{'ticket_state':value}},format='json')


@pytest.mark.parametrize('project_work',[False,True])
@pytest.mark.parametrize('transport',['engine','native','bulk'])
def test_non_status_driven_workflow_allows_manual_status_without_advancing_stage(org, project_work, transport):
    _,issue,instance,states=configured(org,'ticket-feature',project_work)
    owner=org['manager']
    original_step=instance.current_step
    for code in ['in_progress','done','closed','todo']:
        response=update(org,issue,owner,str(states[code].pk) if states else code,transport)
        assert response.status_code in {200,204},response.data
        issue.refresh_from_db();instance.refresh_from_db()
        assert (issue.state_id == states[code].pk) if states else (issue.status == code)
        assert instance.current_step == original_step and instance.status == 'running'
        assert IssueAssignee.objects.get(issue=issue).assignee_id == owner.pk


@pytest.mark.parametrize('transport',['engine','native','bulk'])
def test_manual_status_in_approval_step_does_not_approve_or_reassign(org,transport):
    _,issue,instance,_=configured(org,'ticket-feature',False)
    graph=deepcopy(instance.version.graph)
    graph['steps'][0]['type']='approval'
    graph['steps'][0]['lock_fields']=True
    graph['steps'][0]['editable_fields']=[]
    graph['transitions'][0].update(auto=True,condition={'op':'eq','field':'ticket_state','value':'done'})
    instance.version.graph=graph;instance.version.save()
    response=update(org,issue,org['manager'],'done',transport)
    assert response.status_code==200,response.data
    issue.refresh_from_db();instance.refresh_from_db()
    assert issue.status=='done' and instance.current_step=='triage'
    assert not WorkflowDecision.objects.filter(instance=instance,kind__in=['approve','advance']).exists()
    assert IssueAssignee.objects.get(issue=issue).assignee_id==org['manager'].pk


@pytest.mark.parametrize('transport',['engine','native','bulk'])
def test_manual_status_does_not_advance_paused_step(org,transport):
    _,issue,instance,_=configured(org,'ticket-feature',False)
    client_for(org['manager']).post(f'/api/workspaces/{org["workspace"].slug}/tickets/{issue.pk}/refer/',{'user_id':str(org['colleague'].pk)},format='json')
    from django.utils import timezone
    instance.refresh_from_db()
    run=instance.step_runs.filter(completed_at__isnull=True).latest('entered_at')
    run.paused_at=timezone.now();run.save(update_fields=['paused_at'])
    response=update(org,issue,org['colleague'],'done',transport)
    assert response.status_code==200,response.data
    issue.refresh_from_db();instance.refresh_from_db()
    assert issue.status=='done' and instance.current_step=='implement'


def test_manual_status_still_requires_status_permission_and_ownership(org):
    from plane.app.services.access_control import get_effective_permissions
    from plane.db.models import OrganizationPermission, UserPermissionException
    _,issue,instance,_=configured(org,'ticket-feature',False)
    result=update(org,issue,org['outsider'],'done','engine')
    assert result.status_code in {403,404}
    permission=OrganizationPermission.objects.get(workspace=org['workspace'],code='Issue.Status.Edit')
    UserPermissionException.objects.create(workspace=org['workspace'],user=org['manager'],permission=permission,effect='DENY')
    assert 'Issue.Status.Edit' not in get_effective_permissions(org['manager'],org['workspace'])['permissions']
    result=update(org,issue,org['manager'],'done','engine')
    assert result.status_code==403,result.data
    issue.refresh_from_db()
    assert issue.status=='todo'


@pytest.mark.parametrize('project_work',[False,True])
def test_invalid_status_is_rejected_with_running_workflow(org,project_work):
    _,issue,_,_=configured(org,'ticket-feature',project_work)
    response=update(org,issue,org['manager'],'not-a-valid-status','engine')
    assert response.status_code==400,response.data
    issue.refresh_from_db()
    assert issue.state.name=='باز' if project_work else issue.status=='todo'
