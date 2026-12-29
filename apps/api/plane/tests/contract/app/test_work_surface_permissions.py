from datetime import timedelta
from importlib import import_module
from types import SimpleNamespace

import pytest
from django.db import connection
from django.apps import apps
from django.utils import timezone

from plane.app.services.entity_schema import effective_layout
from plane.db.models import (
    DailyReport,
    DailyReportItem,
    EntityType,
    FormLayout,
    Issue,
    LookupValue,
    OrganizationPermission,
    Project,
    ProjectMember,
    State,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowVersion,
)
from .test_ticket_five import client_for, grant, org, person, ticket  # noqa: F401


pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def workspace_path(org):
    return f"/api/workspaces/{org['workspace'].slug}/"


@pytest.mark.parametrize("with_project", [False, True])
def test_legacy_board_moves_assigned_tickets_with_revision(org, with_project):
    workspace, receiver = org["workspace"], org["employee"]
    grant(receiver, "Issue.Status.Edit")
    client = client_for(receiver)
    if with_project:
        project = Project.objects.create(workspace=workspace, name="Board", identifier="BOARD")
        ProjectMember.objects.create(workspace=workspace, project=project, member=receiver, role=15)
        issue = ticket(org, receiver, project=project)
        target = State.objects.create(
            project=project, workspace=workspace, name="Finished", group="completed", semantic_code="done"
        )
        url = workspace_path(org) + f"projects/{project.pk}/issues/{issue.pk}/"
        update = {"state_id": str(target.pk)}
    else:
        issue = ticket(org, receiver)
        url = workspace_path(org) + f"tasks/{issue.pk}/"
        update = {"status": "done"}
    issue.refresh_from_db()
    payload = {**update, "revision": issue.revision}
    response = client.patch(url, payload, format="json")
    assert response.status_code == (204 if with_project else 200), getattr(response, "data", None)
    issue.refresh_from_db()
    assert (str(issue.state_id) if with_project else issue.status) == next(iter(update.values()))
    assert client.patch(url, payload, format="json").status_code == 409


def test_hidden_phone_status_uses_standalone_options_and_is_editable_in_table(org):
    workspace, receiver = org["workspace"], org["employee"]
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-phone")
    form = FormLayout.objects.get(entity=subtype)
    version = form.published
    schema = effective_layout(subtype.parent, subtype)
    schema["independent"] = True
    status = next(
        binding
        for section in schema["sections"]
        for binding in section["bindings"]
        if binding.get("source") == "work_status"
    )
    status.update(hidden=True, required=True)
    version.schema = schema
    version.save(update_fields=["schema"])
    definition = WorkflowDefinition.objects.create(
        workspace=workspace,
        entity=subtype.parent,
        subtype=subtype,
        title="Phone follow-up",
    )
    WorkflowVersion.objects.create(
        definition=definition,
        number=1,
        status="published",
        graph={
            "steps": [
                {"code": "start", "type": "start", "assignee": {"type": "subject"}, "status_code": "review"},
                {"code": "end", "type": "end", "status_code": "done"},
            ],
            "transitions": [{"code": "close", "from": "start", "to": "end", "kind": "end"}],
        },
    )
    base = workspace_path(org) + "engine/entities/ticket/"
    created = client_for(org["admin"]).post(
        base + "records/",
        {
            "subtype": subtype.code,
            "values": {
                "title": "Phone call",
                "ticket_assignees": [str(receiver.pk)],
                "ticket_phone_reason": "guidance",
                "ticket_phone_date": (timezone.localdate() - timedelta(days=1)).isoformat(),
                "ticket_phone_from": "11:30",
                "ticket_phone_to": "12:00",
            },
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    grant(receiver, "Issue.Status.Edit")
    client = client_for(receiver)
    identifier = created.data["id"]
    assert Issue.objects.get(pk=identifier).status == "review"
    assert WorkflowInstance.objects.get(record_id=identifier).status == "running"
    query = {"record": identifier}
    schema = client.get(base + "schema/", query)
    assert status["field"] not in {field["code"] for field in schema.data["fields"]}
    table = client.get(base + "schema/", {**query, "surface": "table"})
    assert status["field"] in {field["code"] for field in table.data["fields"]}
    options = client.get(base + f"options/{status['field']}/", {**query, "record_scope": "true", "surface": "table"})
    assert options.status_code == 200 and "queued" in {row["id"] for row in options.data["results"]}
    change = {"revision": created.data["revision"], "values": {status["field"]: "queued"}}
    assert client.patch(base + f"records/{identifier}/", change, format="json").status_code == 403
    saved = client.patch(base + f"records/{identifier}/", {**change, "surface": "table"}, format="json")
    assert saved.status_code == 200, saved.data


def test_status_options_follow_the_selected_project_or_the_workspace(org):
    workspace, admin = org["workspace"], org["admin"]
    client = client_for(admin)
    project = Project.objects.create(workspace=workspace, name="Status options", identifier="STAT")
    ProjectMember.objects.create(project=project, workspace=workspace, member=admin, role=20)
    state = State.objects.create(project=project, workspace=workspace, name="Ready for review", group="unstarted")
    base = workspace_path(org) + "engine/entities/ticket/"
    schema = client.get(base + "schema/")
    status = next(field for field in schema.data["fields"] if field["binding"].get("source") == "work_status")
    assert status["config"]["parent_required"] is False

    standalone = client.get(base + f"options/{status['code']}/")
    assert standalone.status_code == 200, standalone.data
    assert "todo" in {row["id"] for row in standalone.data["results"]}
    scoped = client.get(base + f"options/{status['code']}/", {"parent": str(project.id)})
    assert scoped.status_code == 200, scoped.data
    identifiers = {row["id"] for row in scoped.data["results"]}
    assert str(state.id) in identifiers and "todo" not in identifiers


@pytest.mark.parametrize("with_project", [False, True])
def test_kanban_command_moves_only_the_receivers_ticket_to_merged(org, with_project):
    workspace = org["workspace"]
    receiver = person(workspace, "receiver", ["Issue.View", "Issue.Status.Edit", "Project.View"])
    client = client_for(receiver)
    project = None
    target = "merged"
    if with_project:
        project = Project.objects.create(workspace=workspace, name="Kanban", identifier="KANBAN")
        ProjectMember.objects.create(workspace=workspace, project=project, member=receiver, role=15)
        State.objects.create(workspace=workspace, project=project, name="Todo", group="unstarted", default=True)
        state = State.objects.create(
            workspace=workspace, project=project, name="مرج شده", group="completed", semantic_code="merged"
        )
        target = str(state.pk)
    issue = ticket(org, receiver, project=project)
    issue.refresh_from_db()
    endpoint = workspace_path(org) + "tickets/bulk/"
    body = {"action": "status", "ids": [str(issue.id)], "status": target, "revisions": {str(issue.id): issue.revision}}

    denied = person(workspace, "viewer", ["Issue.View", "Issue.Status.Edit", "Issue.ViewUnprojected", "Project.View"])
    if project:
        ProjectMember.objects.create(workspace=workspace, project=project, member=denied, role=15)
    assert client_for(denied).post(endpoint, body, format="json").status_code == (404 if project else 403)
    moved = client.post(endpoint, body, format="json")
    assert moved.status_code == 200, moved.data
    final = moved.data["records"][0]
    assert (final["state_code"] or final["status"]) == "merged"
    assert final["completed_at"] and final["revision"] > issue.revision
    assert client.post(endpoint, body, format="json").status_code == 409


def test_migration_adds_merged_in_order_and_reopens_only_empty_reports(org):
    workspace = org["workspace"]
    project = Project.objects.create(workspace=workspace, name="Existing project", identifier="EXST")
    State.objects.create(workspace=workspace, project=project, name="انجام شده", group="completed", sequence=6)
    State.objects.create(workspace=workspace, project=project, name="درخواست تست", group="started", sequence=7)
    existing = State.objects.create(workspace=workspace, project=project, name="مرج شده", group="started", sequence=8)
    day = timezone.localdate() - timedelta(days=1)
    empty = DailyReport.objects.create(workspace=workspace, user=org["employee"], work_date=day, status="submitted")
    full = DailyReport.objects.create(workspace=workspace, user=org["manager"], work_date=day, status="submitted")
    DailyReportItem.objects.create(report=full, kind="done", text="Existing report content")

    migration = import_module("plane.db.migrations.0203_merged_status_and_empty_reports")
    editor = SimpleNamespace(connection=connection)
    for _ in range(2):
        migration.add_merged_status(apps, editor)
        migration.reopen_empty_reports(apps, editor)

    assert list(State.objects.filter(project=project).order_by("sequence").values_list("name", flat=True)) == [
        "انجام شده", "مرج شده", "درخواست تست",
    ]
    existing.refresh_from_db()
    assert existing.semantic_code == "merged" and existing.group == "completed"
    choices = list(
        LookupValue.objects.filter(category__workspace=workspace, category__code="task-status")
        .order_by("position").values_list("code", flat=True)
    )
    assert choices[choices.index("done") : choices.index("testing") + 1] == ["done", "merged", "testing"]
    empty.refresh_from_db()
    full.refresh_from_db()
    assert empty.status == "draft" and empty.revision == 2
    assert full.status == "submitted" and full.revision == 1


@pytest.mark.parametrize("manager", ["admin", "manager"])
def test_deadline_grant_and_revocation_apply_to_done_tickets(org, manager):
    user, workspace = org["employee"], org["workspace"]
    issue = ticket(org, user, status="done")
    base = workspace_path(org)
    endpoint = base + f"tickets/{issue.id}/target/"
    client, editor = client_for(user), client_for(org[manager])
    assert client.post(endpoint, {"minutes": 180, "reason": "Initial"}, format="json").status_code == 403
    permission = OrganizationPermission.objects.get(workspace=workspace, code="Ticket.TargetSet")
    exception = base + f"organization/users/{user.id}/exceptions/"
    allowed = editor.post(exception, {"permission": str(permission.id), "effect": "ALLOW"}, format="json")
    assert allowed.status_code == 201, allowed.data
    for minutes in (180, 90):
        response = client.post(endpoint, {"minutes": minutes, "reason": "Correction"}, format="json")
        assert response.status_code == 200, response.data
        issue.refresh_from_db()
        assert issue.target_minutes == minutes and issue.status == "done"
    assert editor.delete(exception + f"{allowed.data['id']}/").status_code == 204
    assert client.post(endpoint, {"minutes": 120, "reason": "Revoked"}, format="json").status_code == 403
    if manager == "manager":
        outside = base + f"organization/users/{org['outsider'].id}/exceptions/"
        assert (
            editor.post(outside, {"permission": str(permission.id), "effect": "ALLOW"}, format="json").status_code
            == 403
        )
        assert editor.get(base + f"organization/users/{user.id}/").status_code == 200
        assert editor.get(base + f"organization/users/{org['outsider'].id}/").status_code == 403


def test_administrator_can_be_denied_and_regain_deadline_permission(org):
    admin, workspace = org["admin"], org["workspace"]
    client = client_for(admin)
    base = workspace_path(org)
    permission = OrganizationPermission.objects.get(workspace=workspace, code="Ticket.TargetSet")
    path = base + f"organization/users/{admin.id}/exceptions/"
    denied = client.post(path, {"permission": str(permission.id), "effect": "DENY"}, format="json")
    assert denied.status_code == 201, denied.data
    assert permission.code not in client.get(base + "access/me/").data["permissions"]
    issue = ticket(org, admin)
    target = base + f"tickets/{issue.id}/target/"
    assert client.post(target, {"minutes": 60, "reason": "Denied"}, format="json").status_code == 403
    assert client.delete(path + f"{denied.data['id']}/").status_code == 204
    assert permission.code in client.get(base + "access/me/").data["permissions"]
    assert client.post(target, {"minutes": 60, "reason": "Restored"}, format="json").status_code == 200


def test_administrator_ticket_visibility_respects_revocation(org):
    admin, workspace = org["admin"], org["workspace"]
    client = client_for(admin)
    base = workspace_path(org)
    issue = ticket(org, admin)
    endpoint = base + f"tickets/{issue.id}/core/"
    permission = OrganizationPermission.objects.get(workspace=workspace, code="Issue.View")
    exceptions = base + f"organization/users/{admin.id}/exceptions/"

    assert client.get(endpoint).status_code == 200
    denied = client.post(exceptions, {"permission": str(permission.id), "effect": "DENY"}, format="json")
    assert denied.status_code == 201, denied.data
    assert client.get(endpoint).status_code == 404
    assert client.delete(exceptions + f"{denied.data['id']}/").status_code == 204
    assert client.get(endpoint).status_code == 200


def test_project_bulk_dates_require_deadline_grant(org):
    workspace = org["workspace"]
    receiver = org["employee"]
    project = Project.objects.create(workspace=workspace, name="Deadlines", identifier="DATES")
    ProjectMember.objects.create(workspace=workspace, project=project, member=receiver, role=15)
    issue = ticket(org, receiver, project=project, start_date="2026-01-01")
    url = workspace_path(org) + f"projects/{project.pk}/issue-dates/"
    data = {"updates": [{"id": str(issue.pk), "target_date": "2027-01-01"}]}
    client = client_for(receiver)
    assert client.post(url, data, format="json").status_code == 403
    grant(receiver, "Ticket.TargetSet")
    response = client.post(url, data, format="json")
    assert response.status_code == 200, response.data
    issue.refresh_from_db()
    assert issue.target_date.isoformat() == "2027-01-01"


def test_deadline_grant_is_independent_of_general_edit_access(org):
    viewer = org["outsider"]
    grant(viewer, "Issue.ViewUnprojected", "Ticket.TargetSet")
    issue = ticket(org, org["employee"])
    url = workspace_path(org) + f"tickets/{issue.id}/"
    client = client_for(viewer)
    card = client.get(url + "core/")
    assert card.status_code == 200 and card.data["read_only"]
    assert card.data["deadline"]["can"]["set_target"] is True
    assert client.post(url + "target/", {"minutes": 60, "reason": "Authorized"}, format="json").status_code == 200
