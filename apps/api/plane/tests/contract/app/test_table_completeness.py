"""Complete current values in native tables, schema columns and CSV exports."""
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.db.models import EntityRecord, EntityType, FormLayout, FormVersion, IssueAssignee, Project, ProjectMember, State, WorkspaceTask
from plane.app.services.entity_query import EntityQuery
from .test_unit_manager_followup import publish
from .test_ticket_five import org, ticket, client_for
from .test_ticket_recipient_consistency import legacy_form
from .test_work_table_export import document, export

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def multiple(org, project_work=False):
    extra = {}
    if project_work:
        project = Project.objects.create(workspace=org["workspace"], name="Complete project", identifier="FULL")
        state = State.objects.create(workspace=org["workspace"], project=project, name="باز", group="unstarted")
        for key in ("employee", "colleague", "delegate"):
            ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org[key], role=15)
        extra = {"project": project, "state": state}
    issue = ticket(org, org["employee"], creator=org["employee"], name="All table recipients", **extra)
    for key in ("colleague", "delegate"):
        IssueAssignee.objects.create(workspace=org["workspace"], issue=issue, assignee=org[key])
    removed = IssueAssignee.objects.create(workspace=org["workspace"], issue=issue, assignee=org["outsider"])
    removed.delete()
    issue.assignee = org["employee"]
    issue.save(created_by_id=org["employee"].pk)
    return issue, [str(org[key].pk) for key in ("employee", "colleague", "delegate")]


@pytest.mark.parametrize("project_work", [False, True])
@pytest.mark.parametrize("legacy", [False, True])
def test_all_recipients_reach_table_values_labels_and_exports_without_changing_form_cardinality(org, project_work, legacy):
    workspace = org["workspace"]
    root = legacy_form(org) if legacy else EntityType.objects.get(workspace=workspace, code="ticket")
    issue, expected = multiple(org, project_work)
    base = f"/api/workspaces/{workspace.slug}/"
    field = "assignee" if legacy else "ticket_assignees"
    # Imported records can lack a sidecar; keep that separate regression below.
    record = EntityRecord.objects.filter(entity=root, source_id=issue.pk).first()
    if record is None:
        record = EntityRecord.objects.create(workspace=workspace, entity=root, source_id=issue.pk, number=f"QA-{issue.sequence_id}")
    for viewer in (org["employee"], org["admin"]):
        client = client_for(viewer)
        page = client.get(base + "tasks/table/", {"view": "all", "tabs": "unified", "tab": "all", "q": issue.name})
        assert page.status_code == 200, page.data
        row = next(row["item"] for row in page.data["results"] if str(row["item"]["id"]) == str(issue.pk))
        assert [str(user["id"]) for user in row["assignee_details"]] == expected
        batch = client.get(base + "engine/surfaces/ticket/values/", {
            "ids": str(issue.pk), "columns": f"title,{field}", "include_labels": "true",
        })
        assert batch.status_code == 200, batch.data
        assert batch.data["values"][str(issue.pk)][field] == expected
        assert set(batch.data["labels"][field]) == set(expected)
        detail = client.get(base + f"engine/entities/ticket/records/{issue.pk}/")
        assert detail.status_code == 200, detail.data
        assert detail.data["values"][field] == (expected[0] if legacy else expected)
    query = EntityQuery(root, org["admin"])
    query.rows = query.rows.filter(pk=record.pk)
    query.prepare({"version": 1, "columns": [{"field": field, "width": 180}]})
    assert query.execute(1, 25)["results"][0]["values"][field] == expected
    csv = document(export(org, q=issue.name, columns=[{"field": "native:مسئول", "title": "همهٔ گیرنده‌ها"}]))
    for key in ("employee", "colleague", "delegate"):
        assert org[key].display_name in csv[1][0]
    assert org["outsider"].display_name not in csv[1][0]


def test_imported_native_work_without_sidecar_keeps_every_current_recipient(org):
    root = legacy_form(org)
    issue, expected = multiple(org)
    EntityRecord.objects.filter(entity=root, source_id=issue.pk).delete()
    batch = client_for(org["employee"]).get(f'/api/workspaces/{org["workspace"].slug}/engine/surfaces/ticket/values/', {
        "ids": str(issue.pk), "columns": "title,assignee", "include_labels": "true",
    })
    assert batch.status_code == 200, batch.data
    assert batch.data["values"][str(issue.pk)]["assignee"] == expected


def test_recipient_serialization_does_not_add_one_query_per_work_record(org):
    from plane.app.serializers.workspace_task import WorkspaceTaskSerializer

    first, _ = multiple(org)
    issues = [first, *[ticket(org, org["employee"], creator=org["employee"], name=f"Batch {index}") for index in range(5)]]
    with CaptureQueriesContext(connection) as single:
        one = WorkspaceTaskSerializer(list(WorkspaceTask.objects.filter(pk=first.pk).select_related("assignee", "created_by")), many=True).data
    with CaptureQueriesContext(connection) as many:
        all_rows = WorkspaceTaskSerializer(list(WorkspaceTask.objects.filter(pk__in=[issue.pk for issue in issues]).select_related("assignee", "created_by")), many=True).data
    assert len(one[0]["assignee_details"]) == 3 and len(all_rows) == 6
    assert len(many) <= len(single) + 2, (len(single), len(many))


@pytest.mark.parametrize("legacy_root", [False, True])
def test_root_table_column_resolves_the_actual_subtype_binding_without_restoring_removed_inputs(org, legacy_root):
    workspace, admin = org["workspace"], client_for(org["admin"])
    root = legacy_form(org) if legacy_root else EntityType.objects.get(workspace=workspace, code="ticket")
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-other")
    root_code, child_code = ("assignee", "ticket_assignees") if legacy_root else ("ticket_assignees", "assignee")
    bindings = [{"field": "title", "source": "name", "required": True},
        {"field": child_code, "required": False, **({"source": "assignee_ids"} if child_code == "ticket_assignees" else {})}]
    publish(admin, workspace, subtype, {"independent": True, "sections": [{"id": "main", "bindings": bindings}]})
    issue, expected = multiple(org)
    EntityRecord.objects.update_or_create(entity=root, source_id=issue.pk, defaults={"workspace": workspace, "subtype": subtype, "number": f"QA-{issue.pk}"})
    endpoint = f"/api/workspaces/{workspace.slug}/engine/surfaces/ticket/values/"
    response = client_for(org["employee"]).get(endpoint, {"ids": str(issue.pk), "columns": f"title,{root_code}", "include_labels": "true"})
    assert response.status_code == 200, response.data
    assert response.data["values"][str(issue.pk)][root_code] == expected
    assert set(response.data["labels"][root_code]) == set(expected)
    # A designer removal is respected: matching a table alias must not recreate an input.
    publish(admin, workspace, subtype, {"independent": True, "sections": [{"id": "main", "bindings": bindings[:1]}]})
    removed = client_for(org["employee"]).get(endpoint, {"ids": str(issue.pk), "columns": f"title,{root_code}", "include_labels": "true"})
    assert removed.status_code == 200 and root_code not in removed.data["values"][str(issue.pk)]
