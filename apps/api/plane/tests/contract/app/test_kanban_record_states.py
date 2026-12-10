"""Record-scoped choices let all kanban views target exact project states without deleting options."""
import pytest
from plane.db.models import Project, ProjectMember, State
from plane.utils.work_statuses import WORK_STATUSES
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture
def records(org):
    w, user = org['workspace'], org['employee']
    projects=[]
    for name in ['First','Second']:
        project=Project.objects.create(workspace=w,name=name,identifier=name.upper())
        ProjectMember.objects.create(workspace=w,project=project,member=user,role=15)
        states={code:State.objects.create(workspace=w,project=project,name=title,group=group) for code,title,group in WORK_STATUSES}
        issue=ticket(org,user,project=project,state=states['todo'])
        projects.append((project,states,issue))
    return projects


def test_record_scoped_choices_use_the_actual_project_and_keep_every_status(org,records):
    w=org['workspace'];client=client_for(org['admin'])
    first,second=records
    url=f'/api/workspaces/{w.slug}/engine/entities/ticket/options/ticket_state/'
    for project,states,issue in records:
        response=client.get(url,{'record':str(issue.id),'record_scope':'true','parent':str(first[0].id)})
        assert response.status_code==200,response.data
        assert {r['id'] for r in response.data['results']}=={str(s.id) for s in states.values()}
        assert {title for _,title,_ in WORK_STATUSES}<={r['title'] for r in response.data['results']}
    response=client.get(url,{'record':str(second[2].id),'record_scope':'true','search':'در صف انجام'})
    assert response.status_code==200 and [r['id'] for r in response.data['results']]==[str(second[1]['queued'].id)]


def test_standalone_choices_remain_complete_and_no_record_cannot_use_project_scope(org):
    w=org['workspace'];issue=ticket(org,org['employee'])
    client=client_for(org['admin']);url=f'/api/workspaces/{w.slug}/engine/entities/ticket/options/ticket_state/'
    response=client.get(url,{'record':str(issue.id),'record_scope':'true'})
    assert response.status_code==200,response.data
    assert {code for code,_,_ in WORK_STATUSES}<={r['id'] for r in response.data['results']}
    assert client.get(url,{'record_scope':'true'}).status_code==400


def test_record_scoped_choices_do_not_bypass_ticket_visibility(org,records):
    w=org['workspace'];url=f'/api/workspaces/{w.slug}/engine/entities/ticket/options/ticket_state/'
    response=client_for(org['outsider']).get(url,{'record':str(records[0][2].id),'record_scope':'true'})
    assert response.status_code in (403,404)


def test_kanban_destinations_and_list_only_statuses_remain_editable(org,records):
    w=org['workspace'];client=client_for(org['admin'])
    project,states,issue=records[1]
    url=f'/api/workspaces/{w.slug}/engine/entities/ticket/records/{issue.id}/'
    original_states=set(State.objects.filter(project=project).values_list('id',flat=True))
    for code in ['queued','testing','in_progress','done']:
        current=client.get(url)
        assert current.status_code==200,current.data
        result=client.patch(url,{'values':{'ticket_state':str(states[code].id)},'revision':current.data['revision']},format='json')
        assert result.status_code==200,result.data
        issue.refresh_from_db()
        assert issue.state_id==states[code].id
    assert set(State.objects.filter(project=project).values_list('id',flat=True))==original_states
