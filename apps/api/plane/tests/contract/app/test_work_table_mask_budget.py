"""Field policies remain exact without reading full values for every table row."""

from copy import deepcopy

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from plane.db.models import EntityType, FormLayout, FormVersion, Issue, IssueAssignee
from .test_ticket_five import org, client_for, ticket  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def configure_title(org, **rules):
    entity = EntityType.objects.get(workspace=org["workspace"], code="ticket", parent__isnull=True)
    form = FormLayout.objects.get(entity=entity)
    layout = deepcopy(form.published.schema)
    bindings = [b for section in layout["sections"] for b in section["bindings"]]
    title = next(b for b in bindings if b.get("source") == "name")
    status = next(b for b in bindings if b.get("source") == "work_status")
    title.update(rules)
    if title.get("visible_if"):
        title["visible_if"]["field"] = status["field"]
    form.published = FormVersion.objects.create(
        layout=form, number=form.versions.order_by("-number").first().number + 1, schema=layout
    )
    form.save()


@pytest.mark.parametrize("hidden", [False, True])
def test_static_field_policies_have_constant_page_query_cost(org, hidden):
    configure_title(org, readonly=True, hidden=hidden)
    rows = [
        Issue(
            workspace=org["workspace"],
            name=f"Mask budget {i}",
            sequence_id=i + 1,
            status="todo",
            created_by=org["admin"],
        )
        for i in range(25)
    ]
    Issue.objects.bulk_create(rows)
    IssueAssignee.objects.bulk_create(
        [IssueAssignee(workspace=org["workspace"], issue=row, assignee=org["employee"]) for row in rows]
    )
    counts = []
    client = client_for(org["admin"])
    for size in (10, 25):
        with CaptureQueriesContext(connection) as queries:
            response = client.get(
                f"/api/workspaces/{org['workspace'].slug}/tasks/table/",
                {"view": "all", "tabs": "unified", "include_counts": "false", "page_size": size},
            )
            response.render()
        assert response.status_code == 200, response.data
        assert len(response.data["results"]) == size
        for result in response.data["results"]:
            item = result["item"]
            assert "name" in item["engine_readonly_fields"]
            assert ("name" not in item) is hidden
        counts.append(len(queries))
    assert counts[1] <= counts[0] + 2, counts


def test_value_dependent_field_visibility_still_uses_each_records_status(org):
    configure_title(org, visible_if={"field": "replaced-by-status-field", "op": "eq", "value": "todo"})
    shown = ticket(org, org["employee"], status="todo")
    hidden = ticket(org, org["employee"], status="done")
    response = client_for(org["admin"]).get(
        f"/api/workspaces/{org['workspace'].slug}/tasks/table/",
        {"view": "all", "tabs": "unified", "include_counts": "false"},
    )
    assert response.status_code == 200, response.data
    items = {str(result["item"]["id"]): result["item"] for result in response.data["results"]}
    assert "name" in items[str(shown.id)]
    assert "name" not in items[str(hidden.id)]


@pytest.mark.parametrize("actor", ["admin", "employee"])
def test_read_permission_fast_path_matches_full_effective_policy(org, actor):
    from plane.app.services.access_control import get_effective_permissions, has_permission
    from plane.app.services.entity_schema import schema_request_cache
    from plane.app.services.permission_registry import PERMISSION_REGISTRY

    user, workspace = org[actor], org["workspace"]
    expected = set(get_effective_permissions(user, workspace)["permissions"])
    token = schema_request_cache.set({})
    try:
        for code in PERMISSION_REGISTRY:
            assert has_permission(user, workspace, code) == (code in expected), code
        assert not has_permission(user, workspace, "Page.missing.View")
    finally:
        schema_request_cache.reset(token)
