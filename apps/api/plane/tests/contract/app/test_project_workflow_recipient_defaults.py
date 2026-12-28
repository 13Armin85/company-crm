import pytest

from plane.db.models import (
    IssueAssignee,
    Project,
    ProjectMember,
    State,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowVersion,
)

from .test_recipient_routing_defaults import base, configure_form
from .test_ticket_five import client_for
from .test_ticket_five import org as org_fixture

org = org_fixture
pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def configured_project(org, *, hidden=True, automatic=False):
    workspace = org["workspace"]
    project = Project.objects.create(workspace=workspace, name="Configured project", identifier="CONF")
    for member in (org["employee"], org["manager"], org["colleague"]):
        ProjectMember.objects.create(workspace=workspace, project=project, member=member, role=15)
    State.objects.create(workspace=workspace, project=project, name="Open", group="unstarted", default=True)
    root, subtype = configure_form(
        org,
        {"hidden": hidden, "default": [str(org["outsider"].pk)]},
        [{"field": "project", "source": "project_id"}],
    )
    definition = WorkflowDefinition.objects.create(
        workspace=workspace, entity=root, subtype=subtype, project=project, title="Configured project handoff"
    )
    WorkflowVersion.objects.create(
        definition=definition,
        number=1,
        status="published",
        graph={
            "steps": [
                {"code": "start", "type": "start", "assignee": {"type": "subject"}},
                {"code": "review", "type": "normal", "assignee": {"type": "user", "user_id": str(org["manager"].pk)}},
                {"code": "end", "type": "end"},
            ],
            "transitions": [
                {"code": "submit", "from": "start", "to": "review", "kind": "advance", "auto": automatic},
                {"code": "finish", "from": "review", "to": "end", "kind": "end"},
            ],
        },
    )
    return project, subtype


def assigned_to(identifier):
    return set(IssueAssignee.objects.filter(issue_id=identifier).values_list("assignee_id", flat=True))


@pytest.mark.parametrize("automatic", [False, True])
def test_hidden_out_of_project_default_uses_configured_workflow_handoff(org, automatic):
    project, subtype = configured_project(org, automatic=automatic)
    client = client_for(org["employee"])
    response = client.post(
        base(org) + "engine/entities/ticket/records/",
        {
            "subtype": subtype.code,
            "values": {"title": "Configured project work", "project": str(project.pk)},
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    issue = response.data["id"]
    assert assigned_to(issue) == {org["manager"].pk}
    instance = WorkflowInstance.objects.get(record_id=issue)
    if not automatic:
        moved = client.post(
            base(org) + f"workflows/runs/{instance.pk}/transition/",
            {"revision": instance.revision, "transition": "submit"},
            format="json",
        )
        assert moved.status_code == 200, moved.data
        instance.refresh_from_db()
    assert instance.current_step == "review" and instance.status == "running"
    assert instance.step_runs.get(step_code="review").assignee_id == org["manager"].pk
    assert assigned_to(issue) == {org["manager"].pk}


@pytest.mark.parametrize("recipient,expected", [("colleague", 201), ("upper", 400)])
def test_explicit_project_recipient_still_uses_normal_validation(org, recipient, expected):
    project, subtype = configured_project(org, hidden=False)
    response = client_for(org["employee"]).post(
        base(org) + "engine/entities/ticket/records/",
        {
            "subtype": subtype.code,
            "values": {
                "title": "Explicit recipient",
                "project": str(project.pk),
                "ticket_assignees": [str(org[recipient].pk)],
            },
        },
        format="json",
    )
    assert response.status_code == expected, response.data
    if expected == 201:
        assert assigned_to(response.data["id"]) == {org[recipient].pk}


def test_stale_visible_prefill_sent_by_form_uses_configured_workflow_handoff(org):
    project, subtype = configured_project(org, hidden=False)
    response = client_for(org["employee"]).post(
        base(org) + "engine/entities/ticket/records/",
        {
            "subtype": subtype.code,
            "values": {
                "title": "Project with stale prefill",
                "project": str(project.pk),
                "ticket_assignees": [str(org["outsider"].pk)],
            },
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    assert assigned_to(response.data["id"]) == {org["manager"].pk}


def test_handoff_does_not_assign_inactive_project_member(org):
    project, subtype = configured_project(org)
    ProjectMember.objects.filter(project=project, member=org["manager"]).update(is_active=False)
    response = client_for(org["employee"]).post(
        base(org) + "engine/entities/ticket/records/",
        {
            "subtype": subtype.code,
            "values": {"title": "Project without its reviewer", "project": str(project.pk)},
        },
        format="json",
    )
    assert response.status_code == 400, response.data
