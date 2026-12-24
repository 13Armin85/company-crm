"""Configured multi-select ticket filters share the authorized work-table pipeline."""
import pytest

from plane.db.models import EntityRecord, EntityType, IssueType, Project, ProjectMember
from plane.app.services.entity_issue_types import native_type_for_subtype
from .test_ticket_five import org, ticket, grant
from .test_flat_work_tables import response, ids
from .test_work_table_export import document, export

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def typed(org, code, assignee=None, **extra):
    subtype = EntityType.objects.get(workspace=org["workspace"], code=code)
    issue = ticket(org, assignee or org["employee"], **extra)
    EntityRecord.objects.update_or_create(entity=subtype.parent, source_id=issue.pk, defaults={
        "workspace": org["workspace"], "subtype": subtype, "number": f"QA-{issue.pk}",
    })
    return issue


@pytest.mark.parametrize("view,user", [("all", "admin"), ("mine", "employee")])
def test_or_selection_is_shared_by_rows_counts_options_paging_and_export(org, view, user):
    grant(org["employee"], "Export.Data")
    phone = typed(org, "ticket-phone", name="Phone")
    administrative = typed(org, "ticket-administrative", name="Administrative")
    typed(org, "ticket-other", name="Other")
    params = {"view": view, "user": user, "ticket_types": "ticket-phone,ticket-administrative"}
    expected = {str(phone.pk), str(administrative.pk)}
    assert ids(response(org, **params)) == expected
    assert response(org, **params, counts_only="true").data["tab_counts"]["all"] == 2
    options = response(org, **params, options_for="title")
    assert options.status_code == 200
    assert {item["id"] for item in options.data["options"]} == expected
    assert len(document(export(org, **params))) == 3
    for index in range(12):
        typed(org, "ticket-phone", name=f"Page {index}")
    page = response(org, **params, page=2, page_size=10)
    assert page.status_code == 200 and page.data["count"] == 14 and len(page.data["results"]) == 4


def test_native_fallback_and_explicit_subtype_precedence(org):
    subtype = EntityType.objects.get(workspace=org["workspace"], code="ticket-phone")
    native = native_type_for_subtype(subtype, create=False)
    imported = ticket(org, org["employee"], type=native)
    conflicting = typed(org, "ticket-other", type=native)
    assert ids(response(org, ticket_types="ticket-phone")) == {str(imported.pk)}
    assert ids(response(org, ticket_types="ticket-other")) == {str(conflicting.pk)}


def test_custom_and_imported_types_are_not_hardcoded(org):
    root = EntityType.objects.get(workspace=org["workspace"], code="ticket", parent=None)
    custom = EntityType.objects.create(workspace=org["workspace"], parent=root, code="custom-support", title="Custom", adapter="issue")
    custom_issue = typed(org, custom.code)
    native = IssueType.objects.create(workspace=org["workspace"], name="Imported")
    imported = EntityType.objects.get(workspace=org["workspace"], parent=root, code=f"issue-type-{native.pk}")
    imported_issue = ticket(org, org["employee"], type=native)
    assert ids(response(org, ticket_types=f"{custom.code},{imported.code}")) == {str(custom_issue.pk), str(imported_issue.pk)}


def test_none_has_zero_rows_counts_options_and_only_csv_header(org):
    typed(org, "ticket-phone")
    params = {"ticket_types": "__none__"}
    result = response(org, **params)
    assert result.status_code == 200 and result.data["count"] == 0 and ids(result) == set()
    assert response(org, **params, counts_only="true").data["tab_counts"]["all"] == 0
    assert response(org, **params, options_for="title").data["options"] == []
    assert len(document(export(org, **params))) == 1


@pytest.mark.parametrize("value", ["missing", "__none__,ticket-phone", "x" * 101])
def test_invalid_type_is_readable_validation_error(org, value):
    result = response(org, ticket_types=value)
    assert result.status_code == 400 and "ticket_types" in result.data


def test_type_filter_does_not_bypass_personal_or_project_membership_policy(org):
    mine = typed(org, "ticket-phone")
    typed(org, "ticket-phone", org["outsider"])
    project = Project.objects.create(workspace=org["workspace"], name="Private", identifier="PRV")
    private = typed(org, "ticket-phone", project=project)
    assert ids(response(org, user="employee", view="mine", ticket_types="ticket-phone")) == {str(mine.pk)}
    assert str(private.pk) not in ids(response(org, ticket_types="ticket-phone"))
    ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org["employee"], role=15)
    assert ids(response(org, user="employee", view="mine", ticket_types="ticket-phone")) == {str(mine.pk), str(private.pk)}


def test_inactive_type_is_not_selectable(org):
    EntityType.objects.filter(workspace=org["workspace"], code="ticket-phone").update(is_active=False)
    result = response(org, ticket_types="ticket-phone")
    assert result.status_code == 400 and "ticket_types" in result.data
