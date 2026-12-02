from datetime import timedelta

import pytest
from django.utils import timezone

from plane.db.models import EntityRecord, EntityType, FieldDefinition, Issue, IssueAssignee, IssueSequence, Project, ProjectMember, State
from plane.utils.work_statuses import WORK_STATUSES
from .test_ticket_five import org, ticket, client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def project_for(org, identifier, *, recipient=True):
    project = Project.objects.create(workspace=org["workspace"], name=identifier, identifier=identifier)
    ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org["employee"], role=20)
    if recipient:
        ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org["colleague"], role=15)
    for position, (_, title, group) in enumerate(WORK_STATUSES):
        State.objects.create(workspace=org["workspace"], project=project, name=title, group=group, sequence=position, default=position == 0)
    return project


def existing_ticket(org, *, status="todo"):
    response = client_for(org["employee"]).post(
        f'/api/workspaces/{org["workspace"].slug}/engine/entities/ticket/records/',
        {"subtype": "ticket-other", "values": {"title": "Attach project", "ticket_assignees": [str(org["colleague"].id)]}},
        format="json",
    )
    assert response.status_code == 201, response.data
    row = Issue.objects.get(pk=response.data["id"])
    Issue.objects.filter(pk=row.pk).update(status=status)
    entity = EntityType.objects.get(workspace=org["workspace"], code="ticket")
    record, _ = EntityRecord.objects.get_or_create(workspace=org["workspace"], entity=entity, source_id=row.id, defaults={"number": "ATTACH-1"})
    return row, record


def test_initial_project_can_be_added_and_status_identity_and_recipient_survive(org):
    grant(org["employee"], "Project.View")
    project = project_for(org, "ATT")
    existing = ticket(org, org["employee"], project=project, state=State.objects.filter(project=project).first())
    item, record = existing_ticket(org, status="done")
    original_number = record.number
    finished = timezone.now() - timedelta(days=2)
    Issue.objects.filter(pk=item.pk).update(completed_at=finished)
    field = FieldDefinition.objects.get(workspace=org["workspace"], code="project")
    field.config = {**field.config, "editable_after_create": False}
    field.save()
    client = client_for(org["employee"])
    base = f'/api/workspaces/{org["workspace"].slug}/engine/entities/ticket/'
    schema = client.get(base + "schema/", {"record": str(item.id)})
    assert schema.status_code == 200, schema.data
    assert not next(field for field in schema.data["fields"] if field["code"] == "project")["config"]["readonly"]
    project_field = next(field for field in schema.data["fields"] if field["code"] == "project")
    assert project_field["config"]["editable_after_create"] is True
    assert project_field["binding"]["editable_after_create"] is True
    result = client.patch(base + f"records/{item.id}/", {"revision": record.revision, "values": {"project": str(project.id)}}, format="json")
    assert result.status_code == 200, result.data
    item.refresh_from_db()
    record.refresh_from_db()
    assert item.project_id == project.id and item.state.name == "انجام شده"
    assert item.completed_at == finished
    assert item.sequence_id > existing.sequence_id
    assert result.data["id"] == str(item.id) and record.number == original_number
    assignment = IssueAssignee.objects.get(issue=item)
    assert assignment.assignee_id == org["colleague"].id and assignment.project_id == project.id
    assert IssueSequence.objects.get(issue=item).project_id == project.id
    schema = client.get(base + "schema/", {"record": str(item.id)})
    assert next(field for field in schema.data["fields"] if field["code"] == "project")["config"]["readonly"]
    other_project = project_for(org, "OTHER")
    rejected = client.patch(base + f"records/{item.id}/", {"revision": record.revision, "values": {"project": str(other_project.id)}}, format="json")
    assert rejected.status_code == 400, rejected.data
    item.refresh_from_db()
    assert item.project_id == project.id


def test_invalid_project_recipient_is_rejected_without_partial_changes(org):
    grant(org["employee"], "Project.View")
    project = project_for(org, "NOA", recipient=False)
    item, record = existing_ticket(org)
    original_sequence = item.sequence_id
    response = client_for(org["employee"]).patch(
        f'/api/workspaces/{org["workspace"].slug}/engine/entities/ticket/records/{item.id}/',
        {"revision": record.revision, "values": {"project": str(project.id)}}, format="json",
    )
    assert response.status_code == 400, response.data
    item.refresh_from_db()
    assert item.project_id is None and item.sequence_id == original_sequence
    assert IssueAssignee.objects.get(issue=item).assignee_id == org["colleague"].id


@pytest.mark.parametrize("columns", [1, 2, 3])
def test_published_columns_apply_to_parent_and_empty_inherited_subtype(org, columns):
    from plane.app.services.entity_schema import effective_layout
    from plane.db.models import FormLayout

    grant(org["employee"], "FormDesigner.Access", "FormDesigner.Publish")
    client = client_for(org["employee"])
    base = f'/api/workspaces/{org["workspace"].slug}/engine/'
    entity = EntityType.objects.get(workspace=org["workspace"], code="ticket")
    subtype = EntityType.objects.get(workspace=org["workspace"], code="ticket-other")
    for selected in (entity, subtype):
        form = FormLayout.objects.get(entity=selected)
        draft = {**form.draft, "columns": columns}
        if selected == subtype:
            draft = {"tabs": [], "sections": [], "columns": columns}
        url = base + f"forms/{selected.code}/"
        saved = client.put(url, {"revision": form.revision, "draft": draft}, format="json")
        assert saved.status_code == 200, saved.data
        published = client.post(url, {"revision": saved.data["revision"]}, format="json")
        assert published.status_code == 200, published.data
    result = effective_layout(entity, subtype)
    assert result["sections"] and all(section["columns"] == columns for section in result["sections"])
    schema = client.get(base + "entities/ticket/schema/", {"subtype": subtype.code})
    assert schema.status_code == 200, schema.data
    assert all(section["columns"] == columns for section in schema.data["layout"]["sections"])
