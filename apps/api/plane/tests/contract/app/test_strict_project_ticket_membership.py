"""Project membership is mandatory even for administrators and workflow actors."""
import json

import pytest
from django.http import Http404
from django.utils import timezone

from plane.app.services import workflow_engine
from plane.app.services.access_control import sync_plane_membership
from plane.app.services.entity_records import get_record
from plane.app.services.task_visibility import visible_issues
from plane.db.models import (
    DailyReport, DailyReportItem, EntityType, Issue, Notification, Project, ProjectMember, State,
    WorkflowDefinition, WorkflowInstance, WorkflowStepRun, WorkflowVersion,
)
from .test_ticket_five import org, ticket, client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture
def project_ticket(org):
    workspace = org["workspace"]
    project = Project.objects.create(workspace=workspace, name="Restricted project", identifier="SEC")
    state = State.objects.create(workspace=workspace, project=project, name="باز", group="unstarted")
    issue = ticket(org, org["employee"], creator=org["employee"], project=project, state=state, name="Sensitive project ticket")
    return project, issue


def table(client, workspace, **params):
    result = client.get(f"/api/workspaces/{workspace.slug}/tasks/table/", {
        "view": "all", "tabs": "unified", "tab": "all", "include_counts": "false", **params,
    })
    assert result.status_code == 200, result.data
    return result


@pytest.mark.parametrize("who", ["admin", "employee", "manager", "upper"])
def test_no_grant_or_personal_or_manager_relation_bypasses_membership(org, project_ticket, who):
    workspace, actor = org["workspace"], org[who]
    project, issue = project_ticket
    if who != "admin":
        grant(actor, "Issue.ViewAll", "Issue.ViewUnprojected", "Issue.ViewManagedProjects", "Workflow.View", "Workflow.ViewAll")
    client = client_for(actor)
    path = f"/api/workspaces/{workspace.slug}/"
    def check(allowed):
        assert visible_issues(Issue.objects.filter(pk=issue.pk), actor, workspace.slug).exists() is allowed
        assert (str(issue.pk) in table(client, workspace).content.decode()) is allowed
        assert client.get(path + f"tickets/{issue.pk}/core/").status_code == (200 if allowed else 404)
        assert client.get(path + f"engine/entities/ticket/records/{issue.pk}/").status_code == (200 if allowed else 404)
        assert client.get(path + f"projects/{project.pk}/issues/{issue.pk}/").status_code == (200 if allowed else 403)
        search = client.get(path + "search/", {"entities": "issue", "search": issue.name, "workspace_search": "true"})
        assert search.status_code == 200, search.data
        assert (str(issue.pk) in search.content.decode()) is allowed
    check(False)
    membership = ProjectMember.objects.create(workspace=workspace, project=project, member=actor, role=20 if who == "admin" else 15)
    check(True)
    membership.is_active = False
    membership.save(update_fields=["is_active"])
    check(False)
    membership.is_active = True
    membership.save(update_fields=["is_active"])
    check(True)
    ProjectMember.all_objects.filter(pk=membership.pk).update(deleted_at=timezone.now())
    check(False)


def test_workflow_participation_and_view_all_cannot_reveal_hidden_ticket(org, project_ticket):
    workspace, actor = org["workspace"], org["admin"]
    project, issue = project_ticket
    entity = EntityType.objects.get(workspace=workspace, code="ticket")
    definition = WorkflowDefinition.objects.create(workspace=workspace, entity=entity, title="Restricted workflow")
    graph = {"steps": [{"code": "work", "type": "normal", "assignee": {"type": "subject"}}], "transitions": []}
    version = WorkflowVersion.objects.create(definition=definition, number=1, graph=graph)
    instance = WorkflowInstance.objects.create(workspace=workspace, entity=entity, record_id=issue.pk,
        definition=definition, version=version, current_step="work", subject=actor)
    WorkflowStepRun.objects.create(instance=instance, version=version, step_code="work", step_title="Work",
                                   assignee=actor, entered_at=timezone.now())
    base = f"/api/workspaces/{workspace.slug}/workflows/"
    client = client_for(actor)
    assert not workflow_engine.is_participant(entity, issue.pk, actor)
    assert not workflow_engine.can_view_instance(actor, instance)
    assert client.get(base + "inbox/").data["steps"] == []
    assert client.get(base + "runs/").data["results"] == []
    assert client.get(base + f"records/ticket/{issue.pk}/").status_code == 403
    with pytest.raises(Http404):
        get_record(entity, actor, issue.pk)
    ProjectMember.objects.create(project=project, member=actor, role=20)
    assert workflow_engine.is_participant(entity, issue.pk, actor)
    assert workflow_engine.can_view_instance(actor, instance)
    assert client.get(base + "inbox/").data["steps"][0]["record_id"] == str(issue.pk)
    assert client.get(base + f"records/ticket/{issue.pk}/").status_code == 200


@pytest.mark.parametrize("project_link", [True, False])
@pytest.mark.parametrize("entity_name", ["issue", "workspace_task", "workflow"])
def test_old_notification_titles_are_hidden_on_list_detail_and_mutations(org, project_ticket, project_link, entity_name):
    workspace, actor = org["workspace"], org["admin"]
    project, issue = project_ticket
    notification = Notification.objects.create(workspace=workspace, receiver=actor, project=project if project_link else None,
        entity_name=entity_name, entity_identifier=issue.pk, sender="crm:ticket:test", title=issue.name)
    client = client_for(actor)
    base = f"/api/workspaces/{workspace.slug}/users/notifications/"
    listing = client.get(base, {"all_notifications": "true"})
    assert listing.status_code == 200, listing.data
    assert issue.name not in json.dumps(listing.data)
    assert client.get(base + f"{notification.pk}/").status_code == 404
    assert client.post(base + f"{notification.pk}/read/", {}, format="json").status_code == 404
    ProjectMember.objects.create(project=project, member=actor, role=20)
    assert client.get(base + f"{notification.pk}/").status_code == 200


def test_admin_access_sync_does_not_create_or_reactivate_project_membership(org, project_ticket):
    workspace, actor = org["workspace"], org["admin"]
    project, _ = project_ticket
    sync_plane_membership(workspace, actor)
    assert not ProjectMember.objects.filter(project=project, member=actor).exists()
    membership = ProjectMember.objects.create(project=project, member=actor, role=20, is_active=False)
    sync_plane_membership(workspace, actor)
    membership.refresh_from_db()
    assert not membership.is_active


def test_notification_from_a_previous_project_does_not_reveal_a_moved_ticket(org, project_ticket):
    workspace, actor = org["workspace"], org["admin"]
    current, issue = project_ticket
    previous = Project.objects.create(workspace=workspace, name="Previous project", identifier="PREV")
    ProjectMember.objects.create(project=previous, member=actor, role=20)
    notice = Notification.objects.create(workspace=workspace, receiver=actor, project=previous,
        entity_name="workflow", entity_identifier=issue.pk, sender="crm:workflow", title=issue.name)
    client = client_for(actor)
    url = f"/api/workspaces/{workspace.slug}/users/notifications/{notice.pk}/"
    assert client.get(url).status_code == 404
    ProjectMember.objects.create(project=current, member=actor, role=20)
    assert client.get(url).status_code == 200


def test_daily_report_does_not_display_stored_ticket_text_after_membership_removal(org, project_ticket):
    from plane.app.services.daily_reports import day_payload, save_day
    workspace, actor = org["workspace"], org["admin"]
    project, issue = project_ticket
    today = timezone.localdate()
    report = DailyReport.objects.create(workspace=workspace, user=actor, work_date=today)
    item = DailyReportItem.objects.create(report=report, kind="in_progress", issue=issue, project=project, text=issue.name)
    assert day_payload(workspace, actor, actor, today)["report"]["items"] == []
    save_day(workspace, actor, today, {"revision": report.revision, "items": []})
    assert DailyReportItem.objects.filter(pk=item.pk, issue=issue, text=issue.name).exists()
    ProjectMember.objects.create(project=project, member=actor, role=20)
    assert day_payload(workspace, actor, actor, today)["report"]["items"][0]["text"] == issue.name


def test_linked_tickets_cannot_expose_another_project_in_app_or_public_api(org, project_ticket):
    from rest_framework.test import APIRequestFactory, force_authenticate
    from plane.api.views.issue import IssueRelationListCreateAPIEndpoint
    from plane.db.models import IssueRelation

    workspace, actor = org["workspace"], org["admin"]
    hidden_project, hidden = project_ticket
    own_project = Project.objects.create(workspace=workspace, name="Visible project", identifier="VIS")
    ProjectMember.objects.create(project=own_project, member=actor, role=20)
    visible = ticket(org, project=own_project)
    IssueRelation.objects.create(project=own_project, workspace=workspace, issue=visible, related_issue=hidden, relation_type="relates_to")
    client = client_for(actor)
    path = f"/api/workspaces/{workspace.slug}/projects/{own_project.pk}/issues/{visible.pk}/issue-relation/"
    for allowed in (False, True):
        if allowed:
            ProjectMember.objects.create(project=hidden_project, member=actor, role=20)
        response = client.get(path)
        assert response.status_code == 200, response.data
        assert (str(hidden.pk) in response.content.decode()) is allowed
        expanded = client.get(
            f"/api/workspaces/{workspace.slug}/projects/{own_project.pk}/issues-detail/",
            {"expand": "issue_relation"},
        )
        assert expanded.status_code == 200, expanded.data
        assert (str(hidden.pk) in expanded.content.decode()) is allowed
        request = APIRequestFactory().get(path)
        force_authenticate(request, user=actor)
        public = IssueRelationListCreateAPIEndpoint.as_view()(request, slug=workspace.slug, project_id=own_project.pk, issue_id=visible.pk)
        assert public.status_code == 200, public.data
        assert (str(hidden.pk) in json.dumps(public.data, default=str)) is allowed


def test_team_workload_counts_only_visible_project_tickets(org, project_ticket):
    from plane.app.services.dashboard_team import company_workload

    workspace, actor = org["workspace"], org["admin"]
    project, _ = project_ticket
    assert company_workload(workspace, viewer=actor)[org["employee"].pk]["open_count"] == 0
    ProjectMember.objects.create(project=project, member=actor, role=20)
    assert company_workload(workspace, viewer=actor)[org["employee"].pk]["open_count"] == 1
