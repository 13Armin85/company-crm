"""Server-side paging, search and filters behind the CRM tables."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import (
    Issue,

    OrganizationPermission,
    OrganizationRole,
    OrganizationUnit,
    OrganizationUnitMember,
    Project,
    ProjectMember,
    RolePermission,
    State,
    User,
    UserOrganizationRole,
    WorkspaceMember,
    WorkspaceTask,
)

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def member(workspace, suffix, codes=()):
    user = User.objects.create_user(
        email=f"paging-{suffix}@example.com", username=f"paging-{suffix}", password="SafePassword!2026"
    )
    WorkspaceMember.objects.create(workspace=workspace, member=user, role=15)
    if codes:
        role = OrganizationRole.objects.create(workspace=workspace, name=f"role-{suffix}")
        for permission in OrganizationPermission.objects.filter(workspace=workspace, code__in=codes):
            RolePermission.objects.create(role=role, permission=permission)
        UserOrganizationRole.objects.create(workspace=workspace, user=user, role=role)
    return user


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def test_roles_are_paged_and_searched_on_the_server(session_client, workspace):
    for index in range(23):
        OrganizationRole.objects.create(workspace=workspace, name=f"نقش آزمایشی {index:02d}")
    base = f"/api/workspaces/{workspace.slug}/organization/roles/"
    total = OrganizationRole.objects.filter(workspace=workspace).count()

    first = session_client.get(base, {"page": 1, "page_size": 10})
    assert first.status_code == 200, first.data
    assert first.data["count"] == total
    assert len(first.data["results"]) == 10
    assert first.data["pages"] == -(-total // 10)

    last = session_client.get(base, {"page": 999, "page_size": 10})
    assert last.data["page"] == last.data["pages"]

    # Arabic "ي" finds Persian "ی".
    searched = session_client.get(base, {"page": 1, "q": "آزمايشي 07"})
    assert [row["name"] for row in searched.data["results"]] == ["نقش آزمایشی 07"]

    # Callers that do not ask for a page still get the whole list.
    assert len(session_client.get(base).data) == total


def test_member_task_tabs_follow_received_history_and_sent_rules(workspace, create_user):
    user = member(workspace, "tasks", codes=("Issue.View",))
    manager = create_user

    def task(name, assignee, creator, status="todo"):
        row = WorkspaceTask.objects.create(
            workspace=workspace, name=name, assignee=assignee, status=status, created_by=creator
        )
        Issue.all_objects.filter(id=row.id).update(created_by=creator)
        return row

    task("received", user, manager)
    task("self-created", user, user)
    task("finished", user, manager, status="done")
    task("sent-to-manager", manager, user)
    task("someone-elses", manager, manager)
    project = Project.objects.create(workspace=workspace, name="Visible tickets", identifier="VIS")
    ProjectMember.objects.create(workspace=workspace, project=project, member=user, role=15)
    project_state = State.objects.create(workspace=workspace, project=project, name="In Progress", group="started")
    Issue.objects.create(workspace=workspace, project=project, state=project_state, name="teammate-ticket", created_by=manager)

    client = client_for(user)
    base = f"/api/workspaces/{workspace.slug}/tasks/table/"

    def names(**params):
        response = client.get(base, {"page": 1, **params})
        assert response.status_code == 200, response.data
        return sorted(row["item"]["name"] for row in response.data["results"]), response.data

    current, data = names(view="mine", tab="all")
    assert current == ["received", "self-created", "sent-to-manager"]
    assert data["tab_counts"]["history"] == 4
    assert data["tab_counts"]["done"] == 1
    assert "teammate-ticket" not in names(view="all", tab="all")[0]
    assert "someone-elses" not in names(view="all", tab="history")[0]
    assert names(view="all", tab="history", statuses="Done")[0] == ["finished"]


def test_unit_manager_sees_subordinate_tickets_only_with_project_membership(workspace, create_user):
    manager = member(workspace, "unit-manager", codes=("Issue.View",))
    subordinate = member(workspace, "unit-subordinate", codes=("Issue.View",))
    unrelated = member(workspace, "unrelated", codes=("Issue.View",))
    unit = OrganizationUnit.objects.create(workspace=workspace, title="Support", manager=manager)
    OrganizationUnitMember.objects.create(unit=unit, user=subordinate)
    project = Project.objects.create(workspace=workspace, name="Subordinate project", identifier="SUB")
    ProjectMember.objects.create(workspace=workspace, project=project, member=subordinate, role=15)
    state = State.objects.create(workspace=workspace, project=project, name="Todo", group="unstarted")
    managed = Issue.objects.create(workspace=workspace, project=project, state=state, name="managed-ticket", created_by=subordinate)
    Issue.objects.create(workspace=workspace, project=project, state=state, name="other-ticket", created_by=unrelated)
    Issue.all_objects.filter(id=managed.id).update(created_by=subordinate)
    client = client_for(manager)
    response = client.get(f"/api/workspaces/{workspace.slug}/tasks/table/", {"view": "all", "tab": "all", "page": 1})
    assert response.status_code == 200, response.data
    names = {row["item"]["name"] for row in response.data["results"]}
    assert names == set()
    assert client.get(f"/api/workspaces/{workspace.slug}/tickets/{managed.id}/core/").status_code == 404
    ProjectMember.objects.create(workspace=workspace, project=project, member=manager, role=15)
    response = client.get(f"/api/workspaces/{workspace.slug}/tasks/table/", {"view": "all", "tab": "all", "page": 1})
    assert response.status_code == 200, response.data
    names = {row["item"]["name"] for row in response.data["results"]}
    assert "managed-ticket" in names
    assert "other-ticket" in names
    assert client.get(f"/api/workspaces/{workspace.slug}/tickets/{managed.id}/core/").status_code == 200
    role = UserOrganizationRole.objects.filter(workspace=workspace, user=manager).select_related("role").first().role
    RolePermission.objects.create(role=role, permission=OrganizationPermission.objects.get(workspace=workspace, code="Issue.ViewAll"))
    allowed = client.get(f"/api/workspaces/{workspace.slug}/tasks/table/", {"view": "all"})
    assert allowed.status_code == 200 and "managed-ticket" in str(allowed.data)
    assert "other-ticket" in str(allowed.data)  # Read-all still requires project membership.
    assert client.get(f"/api/workspaces/{workspace.slug}/tickets/{managed.id}/core/").status_code == 200


def test_projects_table_computes_progress_tabs_and_filters(session_client, workspace, create_user):
    project = Project.objects.create(workspace=workspace, name="پروژه نیمه‌کاره", identifier="HALF")
    ProjectMember.objects.create(workspace=workspace, project=project, member=create_user, role=20)
    todo = State.objects.create(workspace=workspace, project=project, name="Open", group="unstarted")
    done = State.objects.create(workspace=workspace, project=project, name="Closed", group="completed")
    Issue.objects.create(workspace=workspace, project=project, name="باز", state=todo)
    Issue.objects.create(workspace=workspace, project=project, name="بسته", state=done)
    base = f"/api/workspaces/{workspace.slug}/projects/table/"

    response = session_client.get(base, {"page": 1, "tab": "active"})
    assert response.status_code == 200, response.data
    row = next(item for item in response.data["results"] if str(item["id"]) == str(project.id))
    assert row["progress"] == 50
    assert response.data["tab_counts"]["completed"] == 0

    filtered = session_client.get(base, {"page": 1, "progress_min": 60})
    assert str(project.id) not in [str(item["id"]) for item in filtered.data["results"]]


def test_members_table_searches_email_and_keeps_role_chips(session_client, workspace, create_user):
    colleague = member(workspace, "colleague", codes=("Issue.View",))
    response = session_client.get(
        f"/api/workspaces/{workspace.slug}/members/", {"page": 1, "q": "paging-colleague@example"}
    )
    assert response.status_code == 200, response.data
    assert [str(row["member"]["id"]) for row in response.data["results"]] == [str(colleague.id)]
    assert "role-colleague" in [role["name"] for role in response.data["results"][0]["organization_roles"]]
