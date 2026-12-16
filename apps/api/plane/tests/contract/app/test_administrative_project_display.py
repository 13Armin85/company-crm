import pytest
from django.utils import timezone
from plane.db.models import EntityType, EntityRecord, FieldDefinition, Project, State
from plane.app.services.work_table_export import native_values
from .test_ticket_five import org, ticket
from .test_initial_ticket_project import project_for
from .test_flat_work_tables import response

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def admin_ticket(org, context_project, **kwargs):
    item = ticket(org, org["employee"], **kwargs)
    root = EntityType.objects.get(workspace=org["workspace"], code="ticket")
    subtype = EntityType.objects.get(workspace=org["workspace"], code="ticket-administrative")
    row, _ = EntityRecord.objects.get_or_create(
        workspace=org["workspace"], entity=root, source_id=item.id, defaults={"number": "ADMIN-" + item.id.hex}
    )
    row.subtype, row.data = subtype, {"project": str(context_project.id)}
    row.save()
    return item, row


def row_for(org, item):
    result = response(org, user="employee", view="mine")
    assert result.status_code == 200, result.data
    return next(row for row in result.data["results"] if str(row["item"]["id"]) == str(item.id))


def test_saved_admin_project_is_displayed_without_scope_or_identity_change(org):
    project = project_for(org, "CONTEXT")
    item, record = admin_ticket(org, project)
    row = row_for(org, item)
    assert row["kind"] == "task"
    assert row["item"]["project_context"] == {
        "id": str(project.id),
        "name": project.name,
        "identifier": project.identifier,
    }
    assert native_values(row, timezone.now(), {}, {})["project"] == project.name
    item.refresh_from_db()
    record.refresh_from_db()
    assert item.project_id is None
    assert record.source_id == item.id and record.data["project"] == str(project.id)


def test_inaccessible_or_hidden_project_name_does_not_leak(org):
    project = Project.objects.create(workspace=org["workspace"], name="Private context", identifier="PRIVATE")
    item, _ = admin_ticket(org, project)
    assert "project_context" not in row_for(org, item)["item"]
    visible = project_for(org, "VISIBLE")
    item, _ = admin_ticket(org, visible)
    field = FieldDefinition.objects.get(workspace=org["workspace"], code="project")
    field.config = {**field.config, "hidden": True}
    field.save()
    assert "project_context" not in row_for(org, item)["item"]


def test_real_project_wins_and_invalid_legacy_values_do_not_break_rows(org):
    first, second = project_for(org, "ACTUAL"), project_for(org, "LEGACY")
    item, _ = admin_ticket(org, second, project=first, state=State.objects.filter(project=first).first())
    row = row_for(org, item)
    assert row["kind"] == "issue" and row["item"]["project_detail"]["name"] == first.name
    assert "project_context" not in row["item"]
    item, record = admin_ticket(org, second)
    record.data = {"project": "invalid legacy value"}
    record.save()
    assert "project_context" not in row_for(org, item)["item"]
