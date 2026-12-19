"""Removing a project control preserves an existing work record's status scope."""

import pytest

from plane.db.models import EntityRecord, EntityType, Project, ProjectMember, State
from plane.utils.work_statuses import WORK_STATUSES
from .test_ticket_five import client_for, org, ticket
from .test_unit_manager_followup import publish

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture(autouse=True)
def configured_web_origin(settings):
    settings.WEB_URL = "http://testserver"


@pytest.fixture
def administrative(org):
    workspace = org["workspace"]
    root = EntityType.objects.get(workspace=workspace, code="ticket", parent__isnull=True)
    subtype = EntityType.objects.get(parent=root, code="ticket-administrative")
    project = Project.objects.create(workspace=workspace, name="Administrative work", identifier="ADM")
    ProjectMember.objects.create(workspace=workspace, project=project, member=org["employee"], role=15)
    states = {
        code: State.objects.create(workspace=workspace, project=project, name=title, group=group)
        for code, title, group in WORK_STATUSES
    }
    issue = ticket(org, org["employee"], project=project, state=states["todo"])
    row, _ = EntityRecord.objects.update_or_create(
        entity=root, source_id=issue.pk,
        defaults={"workspace": workspace, "subtype": subtype, "number": f"ADM-{issue.sequence_id}"},
    )
    publish(client_for(org["admin"]), workspace, subtype, {
        "independent": True,
        "sections": [{"id": "main", "bindings": [
            {"field": "title", "source": "name"},
            {"field": "ticket_state", "source": "work_status"},
        ]}],
    })
    return issue, row, states


@pytest.mark.parametrize("actor", ["admin", "employee"])
@pytest.mark.parametrize("transport", ["engine", "native"])
def test_project_status_updates_without_a_project_input(org, administrative, actor, transport):
    issue, row, states = administrative
    client = client_for(org[actor])
    prefix = f"/api/workspaces/{org['workspace'].slug}/"
    for status in ["queued", "in_progress", "testing", "done"]:
        row.refresh_from_db()
        if transport == "engine":
            path = prefix + f"engine/entities/ticket/records/{issue.pk}/"
            body = {"revision": row.revision, "values": {"ticket_state": str(states[status].pk)}}
        else:
            path = prefix + f"projects/{issue.project_id}/issues/{issue.pk}/"
            body = {"state_id": str(states[status].pk)}
        response = client.patch(path, body, format="json")
        assert response.status_code in {200, 204}, response.data
        issue.refresh_from_db()
        assert issue.state_id == states[status].pk
        assert issue.project_id == states[status].project_id
    assert "project" not in client.get(prefix + f"engine/entities/ticket/records/{issue.pk}/").data["values"]


def test_edit_options_use_the_existing_project_after_input_removal(org, administrative):
    issue, _, states = administrative
    url = f"/api/workspaces/{org['workspace'].slug}/engine/entities/ticket/options/ticket_state/"
    response = client_for(org["employee"]).get(url, {"record": str(issue.pk)})
    assert response.status_code == 200, response.data
    assert {row["id"] for row in response.data["results"]} == {str(state.pk) for state in states.values()}


@pytest.mark.parametrize("transport", ["engine", "native"])
def test_removed_project_input_does_not_allow_foreign_project_status(org, administrative, transport):
    issue, row, states = administrative
    other = Project.objects.create(workspace=org["workspace"], name="Another project", identifier="OTHER")
    foreign = State.objects.create(workspace=org["workspace"], project=other, name="در حال انجام", group="started")
    prefix = f"/api/workspaces/{org['workspace'].slug}/"
    path = prefix + f"engine/entities/ticket/records/{issue.pk}/"
    body = {"revision": row.revision, "values": {"ticket_state": str(foreign.pk)}}
    if transport == "native":
        path = prefix + f"projects/{issue.project_id}/issues/{issue.pk}/"
        body = {"state_id": str(foreign.pk)}
    response = client_for(org["admin"]).patch(path, body, format="json")
    assert response.status_code == 400, response.data
    issue.refresh_from_db()
    assert issue.state_id == states["todo"].pk


def test_standalone_administrative_status_still_uses_workspace_choices(org, administrative):
    _, row, _ = administrative
    issue = ticket(org, org["employee"])
    standalone, _ = EntityRecord.objects.update_or_create(
        entity=row.entity, source_id=issue.pk,
        defaults={"subtype": row.subtype, "workspace": org["workspace"], "number": "ADM-STANDALONE"},
    )
    prefix = f"/api/workspaces/{org['workspace'].slug}/"
    response = client_for(org["employee"]).patch(
        prefix + f"engine/entities/ticket/records/{issue.pk}/",
        {"revision": standalone.revision, "values": {"ticket_state": "in_progress"}}, format="json",
    )
    assert response.status_code == 200, response.data
    issue.refresh_from_db()
    assert issue.status == "in_progress" and issue.project_id is None


def test_administrative_project_context_does_not_change_native_status_scope(org, administrative):
    from .test_ticket_five import grant
    issue, row, _ = administrative
    workspace = org['workspace']
    grant(org['employee'],'Project.View')
    publish(client_for(org['admin']),workspace,row.subtype,{
        'independent':True,'sections':[{'id':'main','bindings':[
            {'field':'title','source':'name'},
            {'field':'project'},
            {'field':'ticket_state','source':'work_status','default':'todo'},
        ]}],
    })
    prefix=f'/api/workspaces/{workspace.slug}/engine/entities/ticket/'
    client=client_for(org['employee'])
    options=client.get(prefix+'options/ticket_state/',{'subtype':row.subtype.code,'parent':str(issue.project_id)})
    assert options.status_code==200,options.data
    assert 'todo' in {choice['id'] for choice in options.data['results']}
    created=client.post(prefix+'records/',{'subtype':row.subtype.code,'values':{
        'title':'Administrative project context','project':str(issue.project_id),
    }},format='json')
    assert created.status_code==201,created.data
    from plane.db.models import Issue
    native=Issue.objects.get(pk=created.data['id'])
    assert native.project_id is None and native.status=='todo'
