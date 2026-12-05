import pytest

from plane.app.services.access_control import get_effective_permissions
from plane.app.services.task_visibility import visible_issues
from plane.db.models import Issue, OrganizationPermission, Project, RolePermission, UserOrganizationRole, UserPermissionException
from .test_ticket_five import org, ticket, grant, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("project_grant,standalone_grant", [(False, False), (True, False), (False, True), (True, True)])
def test_independent_project_and_unprojected_scopes(org, project_grant, standalone_grant):
    user, workspace = org["employee"], org["workspace"]
    project = Project.objects.create(workspace=workspace, name="Restricted project", identifier="SCOPE")
    project_ticket = ticket(org, project=project)
    standalone = ticket(org)
    mine = ticket(org, assignee=user)
    if project_grant:
        grant(user, "Issue.ViewAll")
    if standalone_grant:
        grant(user, "Issue.ViewUnprojected")
    expected = {mine.id}
    if project_grant:
        expected.add(project_ticket.id)
    if standalone_grant:
        expected.add(standalone.id)
    assert set(visible_issues(Issue.objects.filter(workspace=workspace), user, workspace.slug).values_list("id", flat=True)) == expected
    client, base = client_for(user), f"/api/workspaces/{workspace.slug}/"
    response = client.get(base + "tasks/table/", {"view": "all", "tab": "all", "include_counts": "false"})
    assert response.status_code == 200, response.data
    assert {str(row["item"]["id"]) for row in response.data["results"]} == {str(pk) for pk in expected}
    for issue, allowed in ((standalone, standalone_grant), (project_ticket, project_grant), (mine, True)):
        for path in (f"tickets/{issue.id}/core/", f"engine/entities/ticket/records/{issue.id}/"):
            assert client.get(base + path).status_code == (200 if allowed else 404), path
    legacy = client.get(base + "tasks/")
    assert legacy.status_code == 200, legacy.data
    assert {str(row["id"]) for row in legacy.data} == {str(pk) for pk in expected if pk != project_ticket.id}
    navigation = client.get(base + "navigation/")
    paths = {item["path"] for group in navigation.data["categories"] for item in group["items"]}
    assert ("/issues" in paths) == (project_grant or standalone_grant)
    projects = client.get(base + "projects/")
    assert projects.status_code in {200, 403}
    if not project_grant:
        assert str(project.id) not in str(projects.data)


def test_standalone_grant_implies_read_preserves_explicit_deny_and_can_be_revoked(org):
    user, workspace = org["employee"], org["workspace"]
    role_ids = UserOrganizationRole.objects.filter(workspace=workspace, user=user).values("role_id")
    RolePermission.objects.filter(role_id__in=role_ids, permission__code="Issue.View").delete()
    grant(user, "Issue.ViewUnprojected")
    assert {"Issue.View", "Issue.ViewUnprojected"} <= set(get_effective_permissions(user, workspace)["permissions"])
    issue = ticket(org)
    url = f"/api/workspaces/{workspace.slug}/tickets/{issue.id}/core/"
    assert client_for(user).get(url).status_code == 200
    permission = OrganizationPermission.objects.get(workspace=workspace, code="Issue.ViewUnprojected")
    UserPermissionException.objects.create(workspace=workspace, user=user, permission=permission, effect="DENY")
    assert "Issue.ViewUnprojected" not in get_effective_permissions(user, workspace)["permissions"]
    assert client_for(user).get(url).status_code in {403, 404}
    UserPermissionException.objects.filter(user=user).delete()
    permission = OrganizationPermission.objects.get(workspace=workspace, code="Issue.View")
    UserPermissionException.objects.create(workspace=workspace, user=user, permission=permission, effect="DENY")
    assert "Issue.View" not in get_effective_permissions(user, workspace)["permissions"]
    assert client_for(user).get(url).status_code in {403, 404}


def test_administrator_retains_both_scopes(org):
    workspace = org["workspace"]
    issue = ticket(org)
    assert "Issue.ViewUnprojected" in get_effective_permissions(org["admin"], workspace)["permissions"]
    assert client_for(org["admin"]).get(f"/api/workspaces/{workspace.slug}/tickets/{issue.id}/core/").status_code == 200


def test_permission_migration_is_additive_and_idempotent(org):
    import importlib
    from types import SimpleNamespace
    from django.apps import apps
    from django.db import connection

    workspace = org["workspace"]
    grants = list(RolePermission.objects.filter(role__workspace=workspace).order_by("id").values())
    OrganizationPermission.objects.filter(workspace=workspace, code="Issue.ViewUnprojected").update(code="test.migration.existing")
    migration = importlib.import_module("plane.db.migrations.0183_unprojected_ticket_permission")
    editor = SimpleNamespace(connection=connection)
    migration.seed(apps, editor)
    migration.seed(apps, editor)
    assert OrganizationPermission.objects.filter(workspace=workspace, code="Issue.ViewUnprojected", is_active=True).count() == 1
    assert grants == list(RolePermission.objects.filter(role__workspace=workspace).order_by("id").values())
