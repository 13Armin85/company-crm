import pytest
from plane.db.models import OrganizationPermission, RolePermission, UserOrganizationRole, UserPermissionException, Project, ProjectMember, State
from plane.app.services.access_control import get_effective_permissions
from plane.app.services.surface_config import canonical_work_columns
from .test_ticket_five import org, ticket, grant, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_read_all_grant_enables_base_read_and_regular_user_route_without_admin(org):
    user, workspace = org["employee"], org["workspace"]
    roles = UserOrganizationRole.objects.filter(workspace=workspace, user=user).values("role_id")
    RolePermission.objects.filter(role_id__in=roles, permission__code="Issue.View").delete()
    grant(user, "Issue.ViewAll")
    access = get_effective_permissions(user, workspace)
    assert not access["is_admin"] and {"Issue.View", "Issue.ViewAll"} <= set(access["permissions"])
    project = Project.objects.create(workspace=workspace, name="Visible by explicit grant", identifier="GRNT")
    ProjectMember.objects.create(workspace=workspace, project=project, member=user, role=15)
    state = State.objects.create(workspace=workspace, project=project, name="در حال انجام", group="started")
    issue = ticket(org, project=project, state=state)
    base = f"/api/workspaces/{workspace.slug}/"
    client = client_for(user)
    data = client.get(base + "tasks/table/", {"view": "all", "tab": "in_progress", "page": 1, "include_counts": "false"})
    assert data.status_code == 200, data.data
    assert [row["item"]["id"] for row in data.data["results"]] == [str(issue.id)]
    assert str(state.id) in {str(row["id"]) for row in data.data["project_states"][str(project.id)]}
    assert any(item["path"] == "/issues" for group in client.get(base + "navigation/").data["categories"] for item in group["items"])
    permission = OrganizationPermission.objects.get(workspace=workspace, code="Issue.View")
    UserPermissionException.objects.create(workspace=workspace, user=user, permission=permission, effect="DENY")
    assert "Issue.View" not in get_effective_permissions(user, workspace)["permissions"]
    assert client.get(base + "tasks/table/").status_code == 403


def test_in_progress_first_page_does_not_wait_for_global_counts(org):
    user, workspace = org["employee"], org["workspace"]
    active = ticket(org, user, status="in_progress")
    ticket(org, user, status="todo")
    ticket(org, user, status="review")
    ticket(org, user, status="done")
    url = f"/api/workspaces/{workspace.slug}/tasks/table/"
    client = client_for(user)
    fast = client.get(url, {"view": "mine", "tab": "in_progress", "include_counts": "false", "page": 1})
    assert fast.status_code == 200, fast.data
    assert [str(row["item"]["id"]) for row in fast.data["results"]] == [str(active.id)]
    assert fast.data["tab_counts"] == {} and "preset_counts" not in fast.data
    totals = client.get(url, {"view": "mine", "tab": "history", "counts_only": "true", "page": 1})
    assert totals.status_code == 200 and totals.data["results"] == []
    assert totals.data["tab_counts"]["in_progress"] == 1
    assert totals.data["tab_counts"]["history"] == 4


def test_saved_deadline_aliases_upgrade_without_writing_or_dropping_other_columns():
    original = {"columns": ["native:عنوان کار", "native:موعد", "field:due_date", "native:عملیات"], "table_tabs": [{"id": "saved", "columns": ["native:تاریخ اتمام"]}]}
    migrated = canonical_work_columns("ticket", original)
    assert migrated["columns"] == ["native:عنوان کار", "native:مهلت انجام", "native:عملیات"]
    assert migrated["table_tabs"][0]["columns"] == ["native:مهلت انجام"]
    assert original["columns"][1] == "native:موعد"
    assert canonical_work_columns("project", original) == original
