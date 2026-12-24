"""The two work-list categories share paging, counters, export and row policy."""
import importlib
from copy import deepcopy
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection

from plane.db.models import DashboardConfiguration, EntityRecord, EntityType, OrganizationPermission, Project, ProjectMember, RolePermission
from plane.app.services.entity_issue_types import native_type_for_subtype
from .test_ticket_five import org, ticket, grant
from .test_flat_work_tables import response, ids
from .test_work_table_export import document, export

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def administrative(org, assignee, **extra):
    subtype = EntityType.objects.get(workspace=org["workspace"], code="ticket-administrative")
    issue = ticket(org, assignee=assignee, name="Administrative work", **extra)
    EntityRecord.objects.update_or_create(entity=subtype.parent, source_id=issue.pk, defaults={
        "workspace": org["workspace"], "subtype": subtype, "number": f"QA-{issue.pk}",
    })
    return issue


@pytest.mark.parametrize("project_work", [False, True])
def test_categories_filter_rows_counters_options_and_csv_in_both_visibility_scopes(org, project_work):
    grant(org["employee"], "Export.Data")
    extra = {"project": Project.objects.create(workspace=org["workspace"], name="Group project", identifier="GRP")} if project_work else {}
    if project_work:
        ProjectMember.objects.create(workspace=org["workspace"], project=extra["project"], member=org["employee"], role=15)
        ProjectMember.objects.create(workspace=org["workspace"], project=extra["project"], member=org["admin"], role=20)
    mine_ticket = ticket(org, org["employee"], name="Regular ticket", **extra)
    mine_admin = administrative(org, org["employee"], **extra)
    secret_admin = administrative(org, org["outsider"])
    untyped = ticket(org, org["outsider"], name="Legacy untyped")
    assert ids(response(org)) == {str(row.pk) for row in (mine_ticket, mine_admin, secret_admin, untyped)}
    for group, admin_expected, mine_expected in (
        ("tickets", [mine_ticket, untyped], [mine_ticket]),
        ("administrative", [mine_admin, secret_admin], [mine_admin]),
    ):
        for user, view, expected in (("admin", "all", admin_expected), ("employee", "mine", mine_expected)):
            params = {"user": user, "view": view, "work_group": group}
            assert ids(response(org, **params)) == {str(row.pk) for row in expected}
            counts = response(org, **params, counts_only="true").data["tab_counts"]
            assert counts["all"] == len(expected)
            options = response(org, **params, options_for="title")
            assert options.status_code == 200 and {option["id"] for option in options.data["options"]} == {str(row.pk) for row in expected}
            assert len(document(export(org, user=user, view=view, work_group=group))) == len(expected) + 1


def test_native_type_fallback_covers_imports_but_an_explicit_subtype_is_authoritative(org):
    subtype = EntityType.objects.get(workspace=org["workspace"], code="ticket-administrative")
    native = native_type_for_subtype(subtype, create=False)
    imported = ticket(org, org["employee"], type=native)
    empty_sidecar = ticket(org, org["employee"], type=native)
    explicit_other = ticket(org, org["employee"], type=native)
    EntityRecord.objects.filter(entity=subtype.parent, source_id=imported.pk).delete()
    for issue, child in ((empty_sidecar, None), (explicit_other, EntityType.objects.get(workspace=org["workspace"], code="ticket-other"))):
        EntityRecord.objects.update_or_create(entity=subtype.parent, source_id=issue.pk, defaults={
            "workspace": org["workspace"], "subtype": child, "number": f"QA-{issue.pk}",
        })
    assert ids(response(org, work_group="administrative")) == {str(imported.pk), str(empty_sidecar.pk)}
    assert ids(response(org, work_group="tickets")) == {str(explicit_other.pk)}


def test_category_paging_is_applied_after_scope_and_before_serialization(org):
    for index in range(12):
        administrative(org, org["employee"])
        ticket(org, org["employee"], name=f"Other category {index}")
    page = response(org, user="employee", view="mine", work_group="administrative", page=2, page_size=10)
    assert page.status_code == 200 and page.data["count"] == 12 and len(page.data["results"]) == 2
    assert len(document(export(org, work_group="administrative", page=2, page_size=10))) == 13


def test_unknown_category_is_a_readable_validation_error(org):
    result = response(org, work_group="unknown")
    assert result.status_code == 400 and "work_group" in result.data


@pytest.mark.parametrize("migration,old_title,new_title", [
    ("0190_smart_search_labels", "دستیار هوشمند", "سرچ هوشمند"),
    ("0191_intelligent_search_labels", "سرچ هوشمند", "جست و جوی هوشمند"),
])
def test_smart_search_data_migration_preserves_custom_widgets_and_permission_grants(org, migration, old_title, new_title):
    workspace = org["workspace"]
    tabs = [{"id": "main", "title": "Personal", "widgets": [
        {"id": "default", "type": "assistant", "title": old_title, "config": {}, "x": 3},
        {"id": "custom", "type": "assistant", "title": "My analysis", "config": {}},
        {"id": "note", "type": "note", "title": old_title, "config": {}},
    ]}]
    layout = DashboardConfiguration.objects.create(workspace=workspace, user=org["employee"], tabs=deepcopy(tabs))
    permission = OrganizationPermission.objects.get(workspace=workspace, code="Assistant.View")
    OrganizationPermission.objects.filter(pk=permission.pk).update(name=f"مشاهدهٔ {old_title}", description=f"مشاهدهٔ {old_title}")
    grant_ids = set(RolePermission.objects.filter(permission=permission).values_list("pk", flat=True))
    rename = importlib.import_module(f"plane.db.migrations.{migration}").rename_labels
    rename(apps, SimpleNamespace(connection=connection))
    layout.refresh_from_db(); permission.refresh_from_db()
    assert layout.tabs[0]["widgets"][0]["title"] == new_title and layout.revision == 2
    assert layout.tabs[0]["widgets"][1:] == tabs[0]["widgets"][1:]
    assert layout.tabs[0]["widgets"][0]["x"] == 3
    assert permission.name == permission.description == f"مشاهدهٔ {new_title}"
    assert set(RolePermission.objects.filter(permission=permission).values_list("pk", flat=True)) == grant_ids
    rename(apps, SimpleNamespace(connection=connection))
    layout.refresh_from_db()
    assert layout.revision == 2
