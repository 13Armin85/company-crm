"""Bound read costs without weakening native field, organization or project policies."""

import os
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from plane.app.services.entity_schema import schema_request_cache
from plane.app.services.organizational_tasks import manager_scope
from plane.app.services.dashboard_team import company_administrators
from plane.db.models import RolePermission, OrganizationRole, UserOrganizationRole
from .test_ticket_five import org as org, client_for, ticket

pytestmark = [pytest.mark.django_db, pytest.mark.contract]
BASELINE = os.environ.get("PERFORMANCE_BASELINE") == "1"


@pytest.mark.parametrize("actor_key", ["admin", "manager", "employee"])
def test_organization_scope_reuses_reads_only_inside_one_request(org, actor_key):
    user, workspace = org[actor_key], org["workspace"]
    token = schema_request_cache.set({})
    try:
        expected = manager_scope(user, workspace)
        with CaptureQueriesContext(connection) as repeated:
            for _ in range(10):
                assert manager_scope(user, workspace) == expected
        print("MANAGER_SCOPE_REPEAT_QUERIES", actor_key, len(repeated))
        if not BASELINE:
            assert len(repeated) == 0
    finally:
        schema_request_cache.reset(token)
    if actor_key == "manager":
        org["team"].manager = None
        org["team"].save()
        assert manager_scope(user, workspace) is None


def test_administrator_listing_keeps_exact_policy_with_bounded_queries(org):
    from plane.app.services.access_control import has_permission
    from plane.app.services.task_policy import is_workspace_administrator
    from plane.db.models import UserPermissionException, OrganizationPermission

    workspace = org["workspace"]
    # Preserve both built-in administrators and effective custom/direct grants.
    permission = OrganizationPermission.objects.get(workspace=workspace, code="Role.Permission.Assign")
    for key in ["employee", "colleague", "outsider"]:
        role = OrganizationRole.objects.get(name=f"role-{org[key].username}")
        RolePermission.objects.get_or_create(role=role, permission=permission)
    UserPermissionException.objects.create(
        workspace=workspace, user=org["delegate"], permission=permission, effect="ALLOW"
    )
    candidates = [org[key] for key in ["admin", "employee", "colleague", "outsider", "delegate"]]
    expected = {
        user.id
        for user in candidates
        if is_workspace_administrator(user, workspace) or has_permission(user, workspace, "Role.Permission.Assign")
    }
    with CaptureQueriesContext(connection) as captured:
        result = {user.id for user in company_administrators(workspace)}
    assert result == expected
    print("ADMINISTRATOR_LIST_QUERIES", len(captured))
    if not BASELINE:
        assert len(captured) < 70
    UserOrganizationRole.objects.filter(workspace=workspace, user=org["admin"], role__system_key="admin").update(
        is_active=False
    )
    assert org["admin"].id not in {user.id for user in company_administrators(workspace)}


def test_count_payload_does_not_load_unrelated_native_field_policies(org):
    from plane.app.services.entity_legacy import mask_native_response
    from rest_framework.response import Response
    from rest_framework.test import APIRequestFactory

    request = APIRequestFactory().get(f"/api/workspaces/{org['workspace'].slug}/tasks/table/?counts_only=true")
    request.user = org["employee"]
    response = Response({"results": [], "tab_counts": {"all": 0}, "count": 0})
    token = schema_request_cache.set({})
    try:
        with CaptureQueriesContext(connection) as captured:
            mask_native_response(request, response)
        assert response.data == {"results": [], "tab_counts": {"all": 0}, "count": 0}
        print("EMPTY_PAYLOAD_MASK_QUERIES", len(captured))
        if not BASELINE:
            assert not captured
    finally:
        schema_request_cache.reset(token)


@pytest.mark.parametrize("actor_key", ["admin", "manager", "employee"])
def test_work_page_and_counts_cost_does_not_grow_with_each_recipient(org, actor_key):
    workspace = org["workspace"]
    client = client_for(org[actor_key])
    for index in range(25):
        ticket(org, org[actor_key], creator=org[actor_key], name=f"Performance row {index}")
    url = f"/api/workspaces/{workspace.slug}/tasks/table/"
    params = {"view": "all" if actor_key == "admin" else "mine", "tabs": "unified", "include_counts": "false"}
    with CaptureQueriesContext(connection) as first:
        one = client.get(url, {**params, "page_size": 10})
    with CaptureQueriesContext(connection) as many:
        page = client.get(url, {**params, "page_size": 25})
    assert one.status_code == page.status_code == 200
    assert len(one.data["results"]) == 10
    assert len(page.data["results"]) == 25
    print("WORK_PAGE_QUERY_BUDGET", actor_key, len(first), len(many))
    if not BASELINE:
        assert len(many) <= len(first) + 2


def test_workload_aggregates_preserve_multi_recipients_direct_fallback_and_project_scope(org):
    from datetime import timedelta
    from django.utils import timezone
    from plane.app.services.dashboard_team import company_workload
    from plane.db.models import Issue, IssueAssignee, Project, State

    workspace, now = org["workspace"], timezone.now()
    project = Project.objects.create(workspace=workspace, name="Aggregate scope", identifier="AGG")
    state = State.objects.create(workspace=workspace, project=project, name="در حال انجام", group="started")
    historical_ids = []
    for index in range(40):
        issue = ticket(org, org["employee"], status="in_progress")
        historical_ids.append(issue.id)
        Issue.objects.filter(pk=issue.pk).update(assignee=org["outsider"])
        IssueAssignee.objects.create(workspace=workspace, issue=issue, assignee=org["colleague"])
    # Model writes now enforce one active ticket. This aggregation fixture
    # deliberately represents historical multi-active data, independent of that
    # write policy, so the aggregate must still count every stored active row.
    direct = ticket(org, assignee=None, status="queued")
    Issue.objects.filter(pk=direct.pk).update(assignee=org["outsider"])
    project_item = ticket(org, org["employee"], project=project, state=state)
    Issue.objects.filter(pk=project_item.pk).update(target_date=(now - timedelta(days=1)).date())
    Issue.objects.filter(pk__in=historical_ids).update(status="in_progress")
    with CaptureQueriesContext(connection) as captured:
        counts = company_workload(workspace, now=now)
    assert counts[org["employee"].pk] == {"open_count": 41, "in_progress_count": 41, "overdue_count": 1}
    assert counts[org["colleague"].pk] == {"open_count": 40, "in_progress_count": 40, "overdue_count": 0}
    assert counts[org["outsider"].pk] == {"open_count": 1, "in_progress_count": 0, "overdue_count": 0}
    assert len(captured) == 2
    assert all("GROUP BY" in query["sql"] for query in captured)
    scoped = company_workload(workspace, now=now, project_ids=[project.pk])
    assert scoped[org["employee"].pk] == {"open_count": 1, "in_progress_count": 1, "overdue_count": 1}
    assert scoped[org["colleague"].pk]["open_count"] == 0
    IssueAssignee.objects.filter(issue=project_item).delete()
    Issue.objects.filter(pk=project_item.pk).update(assignee=org["outsider"])
    assert company_workload(workspace, now=now, project_ids=[project.pk])[org["outsider"].pk]["open_count"] == 1
