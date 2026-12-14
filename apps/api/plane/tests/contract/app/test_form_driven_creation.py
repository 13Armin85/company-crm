from copy import deepcopy

import pytest

from plane.app.services.entity_issue_types import DEFAULT_TICKET_TYPES
from plane.app.services.entity_schema import effective_layout, initialize_engine
from plane.db.models import EntityType, FieldDefinition, FormLayout, Issue, IssueAssignee, SupportActivity
from .test_ticket_five import org, client_for, ticket
from .test_unit_manager_followup import publish

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def independent(org, subtype, bindings):
    workspace = org["workspace"]
    entity = EntityType.objects.get(workspace=workspace, code=subtype)
    layout = {
        "independent": True, "columns": 2,
        "sections": [{"id": "custom", "columns": 2, "bindings": bindings}],
    }
    publish(client_for(org["admin"]), workspace, entity, layout)
    return entity


@pytest.mark.parametrize("subtype", [f"ticket-{code}" for code, _ in DEFAULT_TICKET_TYPES])
def test_member_can_create_from_title_only_custom_form(org, subtype):
    entity = independent(org, subtype, [{"field": "title", "source": "name", "required": True}])
    workspace = org["workspace"]
    client = client_for(org["employee"])
    url = f"/api/workspaces/{workspace.slug}/engine/entities/ticket/"
    schema = client.get(url + "schema/", {"subtype": subtype})
    assert schema.status_code == 200
    assert {field["code"] for field in schema.data["fields"]} == {"title"}
    created = client.post(url + "records/", {"subtype": subtype, "values": {"title": "Customized work"}}, format="json")
    assert created.status_code == 201, created.data
    issue = Issue.objects.get(pk=created.data["id"])
    assert issue.type.external_id == subtype
    assert not IssueAssignee.objects.filter(issue=issue).exists()
    assert not SupportActivity.objects.filter(issue=issue).exists()
    # Startup/catalog initialization must not undo the administrator's published form.
    initialize_engine(workspace)
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    assert {binding["field"] for section in effective_layout(root, entity)["sections"] for binding in section["bindings"]} == {"title"}


@pytest.mark.parametrize("required", [False, True])
def test_recipient_requirement_comes_from_published_binding(org, required):
    subtype = independent(org, "ticket-administrative", [
        {"field": "title", "source": "name", "required": True},
        {"field": "ticket_assignees", "source": "assignee_ids", "required": required},
    ])
    url = f"/api/workspaces/{org['workspace'].slug}/engine/entities/ticket/records/"
    response = client_for(org["employee"]).post(url, {
        "subtype": subtype.code, "values": {"title": "Recipient policy"},
    }, format="json")
    assert response.status_code == (400 if required else 201), response.data
    if required:
        assert "ticket_assignees" in response.data


def test_removing_native_fields_preserves_existing_recipient_and_status(org):
    issue = ticket(org, org["employee"], creator=org["employee"], status="review")
    root = EntityType.objects.get(workspace=org["workspace"], code="ticket")
    form = FormLayout.objects.get(entity=root)
    layout = deepcopy(form.published.schema)
    for section in layout["sections"]:
        section["bindings"] = [binding for binding in section["bindings"] if binding.get("source") not in {"assignee_ids", "work_status"}]
    publish(client_for(org["admin"]), org["workspace"], root, layout)
    client = client_for(org["employee"])
    url = f"/api/workspaces/{org['workspace'].slug}/engine/entities/ticket/records/{issue.pk}/"
    current = client.get(url)
    response = client.patch(url, {"revision": current.data["revision"], "values": {"title": "Edited customized work"}}, format="json")
    assert response.status_code == 200, response.data
    issue.refresh_from_db()
    assert issue.status == "review"
    assert IssueAssignee.objects.filter(issue=issue, assignee=org["employee"]).exists()


@pytest.mark.parametrize("settings", [{"hidden": True}, {"visible_if": {"field": "title", "op": "eq", "value": "Other"}}])
def test_recipient_hidden_by_form_does_not_block_creation(org, settings):
    subtype = independent(org, "ticket-administrative", [
        {"field": "title", "source": "name", "required": True},
        {"field": "ticket_assignees", "source": "assignee_ids", "required": True, **settings},
    ])
    response = client_for(org["employee"]).post(
        f"/api/workspaces/{org['workspace'].slug}/engine/entities/ticket/records/",
        {"subtype": subtype.code, "values": {"title": "Hidden recipient"}}, format="json",
    )
    assert response.status_code == 201, response.data


def test_required_custom_input_can_be_removed_then_readded(org):
    FieldDefinition.objects.create(
        workspace=org["workspace"], code="custom_required", title="Custom required", kind="short_text", config={"required": True},
    )
    title = {"field": "title", "source": "name", "required": True}
    client = client_for(org["employee"])
    url = f"/api/workspaces/{org['workspace'].slug}/engine/entities/ticket/records/"
    for included in (True, False, True):
        subtype = independent(org, "ticket-administrative", [title, *([{"field": "custom_required"}] if included else [])])
        result = client.post(url, {"subtype": subtype.code, "values": {"title": "Changed form"}}, format="json")
        assert result.status_code == (400 if included else 201), result.data
        if included:
            assert "custom_required" in result.data


def test_optional_or_removed_phone_interval_is_not_reintroduced(org):
    title = {"field": "title", "source": "name", "required": True}
    interval = [
        {"field": code, "required": False}
        for code in ("ticket_phone_date", "ticket_phone_from", "ticket_phone_to")
    ]
    client = client_for(org["employee"])
    url = f"/api/workspaces/{org['workspace'].slug}/engine/entities/ticket/records/"
    for configured in (interval, interval[:1], []):
        independent(org, "ticket-phone", [title, *configured])
        initialize_engine(org["workspace"])
        result = client.post(url, {"subtype": "ticket-phone", "values": {"title": "Optional phone"}}, format="json")
        assert result.status_code == 201, result.data
