"""Current recipients must agree across lists, summaries, record forms and exports."""

from copy import deepcopy

import pytest

from plane.app.services import ticket_core as core
from plane.app.services.entity_query import EntityQuery
from plane.db.models import EntityRecord, EntityType, FieldDefinition, FormLayout, FormVersion, IssueAssignee, Project, ProjectMember, State
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def legacy_form(org):
    entity = EntityType.objects.get(workspace=org["workspace"], code="ticket")
    FieldDefinition.objects.update_or_create(workspace=org["workspace"], code="assignee", defaults={"title": "گیرنده", "kind": "user", "config": {}, "is_active": True})
    form = FormLayout.objects.get(entity=entity)
    schema = deepcopy(form.published.schema)
    for section in schema["sections"]:
        section["bindings"] = [{"field": "assignee"} if binding.get("source") == "assignee_ids" else binding for binding in section["bindings"]]
    form.published = FormVersion.objects.create(layout=form, number=form.versions.count() + 1, schema=schema)
    form.draft = schema
    form.save()
    return entity


@pytest.mark.parametrize("in_project", [False, True])
def test_repeated_referrals_ignore_stale_form_recipient_in_every_surface(org, in_project):
    entity = legacy_form(org)
    extra = {}
    if in_project:
        project = Project.objects.create(workspace=org["workspace"], name="Recipient contract", identifier="RCPT")
        state = State.objects.create(workspace=org["workspace"], project=project, name="باز", group="unstarted", default=True)
        for user in [org["employee"], org["manager"], org["colleague"], org["admin"]]:
            ProjectMember.objects.create(workspace=org["workspace"], project=project, member=user, role=20)
        extra = {"project": project, "state": state}
    issue = ticket(org, org["employee"], creator=org["employee"], name="Recipient-consistency-contract", **extra)
    record, _ = EntityRecord.objects.get_or_create(workspace=org["workspace"], entity=entity, source_id=issue.id,
        defaults={"number": "RECIPIENT-1", "created_by": org["employee"]})
    record.data = {**record.data, "assignee": str(org["employee"].id)}
    record.save()
    client = client_for(org["admin"])
    base = f'/api/workspaces/{org["workspace"].slug}/'
    actor = org["employee"]
    for recipient in [org["manager"], org["colleague"], org["employee"]]:
        core.refer(org["workspace"], actor, issue.id, {"user_id": str(recipient.id)})
        actor = recipient
        detail = client.get(base + f"engine/entities/ticket/records/{issue.id}/")
        assert detail.status_code == 200, detail.data
        assert detail.data["values"]["assignee"] == str(recipient.id)
        summary = client.get(base + f"engine/entities/ticket/records/{issue.id}/summary/")
        assert summary.status_code == 200, summary.data
        assert next(field for field in summary.data["fields"] if field["field"] == "assignee")["value"] == str(recipient.id)
        query = EntityQuery(entity, org["admin"])
        query.rows = query.rows.filter(id=record.id)
        query.prepare({"version": 1, "columns": [{"field": "assignee", "width": 180}], "filter": {"op": "and", "rules": [{"field": "assignee", "op": "eq", "value": str(recipient.id)}]}})
        rows = query.execute(1, 25)["results"]
        assert len(rows) == 1 and rows[0]["values"]["assignee"] == str(recipient.id)
        table = client.get(base + "tasks/table/", {"view": "all", "q": issue.name})
        assert table.status_code == 200, table.data
        matching = [row["item"] for row in table.data["results"] if str(row["item"]["id"]) == str(issue.id)]
        assert len(matching) == 1, table.data
        item = matching[0]
        table_recipient = item["assignee_details"][0]["id"] if in_project else item["assignee_id"]
        assert str(table_recipient) == str(recipient.id)
        assert str(item["created_by"]) == str(org["employee"].id)
        assert str(item["created_by_detail"]["id"]) == str(org["employee"].id)
    record.refresh_from_db()
    assert record.data["assignee"] == str(org["employee"].id)


def test_multiple_current_recipients_have_same_primary_for_every_viewer(org):
    from plane.app.views.workspace.task_history import PersonalIssueSerializer
    legacy_form(org)
    project = Project.objects.create(workspace=org["workspace"], name="Multiple recipients", identifier="MULTI")
    state = State.objects.create(workspace=org["workspace"], project=project, name="باز", group="unstarted", default=True)
    issue = ticket(org, org["employee"], project=project, state=state)
    IssueAssignee.objects.create(workspace=org["workspace"], project=project, issue=issue, assignee=org["colleague"])
    issue.current_assignments = list(issue.issue_assignee.select_related("assignee"))
    for viewer in [org["admin"], org["employee"], org["colleague"]]:
        data = PersonalIssueSerializer(issue, context={"user_id": viewer.id}).data
        assert str(data["assignee_details"][0]["id"]) == str(org["employee"].id)
