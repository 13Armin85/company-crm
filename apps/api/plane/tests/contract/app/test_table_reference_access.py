"""Contextual names, bounded page reads and designer-controlled workflow inputs."""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.app.services import workflow_engine as workflows
from plane.app.services.access_control import has_permission
from plane.app.services.entity_schema import schema_request_cache
from plane.db.models import EntityRecord, EntityType, FieldDefinition, FormLayout, IssueAssignee, User, WorkflowInstance
from .test_ticket_five import org, client_for
from .test_entity_engine import make_entity, create_record
from .test_unit_manager_followup import publish

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def reference_setup(org):
    workspace, admin = org["workspace"], client_for(org["admin"])
    engine = (workspace, org["admin"], admin)
    bindings, expected = [], {}
    for code, title in (("city-ref", "شهرداری مرکزی"), ("subsystem-ref", "زیرسیستم مالی")):
        target, _ = make_entity(engine, code=code)
        destination = create_record(engine, target, {"title": title})
        field = FieldDefinition.objects.create(workspace=workspace, code=code, title=title, kind="relation", relation_entity=target)
        bindings.append({"field": field.code})
        expected[code] = (destination["id"], title)
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-other")
    layout = {"independent": True, "sections": [{"id": "main", "columns": 2, "bindings": [
        {"field": "title", "source": "name", "required": True},
        {"field": "ticket_assignees", "source": "assignee_ids"}, *bindings,
    ]}]}
    publish(admin, workspace, subtype, layout)
    created = admin.post(f"/api/workspaces/{workspace.slug}/engine/entities/ticket/records/", {
        "subtype": subtype.code, "values": {"title": "Visible work", "ticket_assignees": [str(org["employee"].pk)],
        **{code: value[0] for code, value in expected.items()}},
    }, format="json")
    assert created.status_code == 201, created.data
    expected["ticket_assignees"] = (str(org["employee"].pk), "employee")
    return root, str(created.data["id"]), expected


@pytest.mark.parametrize("actor", ["employee", "manager", "admin"])
def test_authorized_work_shows_reference_names_without_destination_browse_permission(org, actor):
    root, identifier, expected = reference_setup(org)
    response = client_for(org[actor]).get(f'/api/workspaces/{org["workspace"].slug}/engine/surfaces/ticket/values/', {
        "ids": identifier, "columns": ",".join(expected), "include_labels": "true",
    })
    assert response.status_code == 200, response.data
    assert identifier in response.data["values"]
    for code, (selected, title) in expected.items():
        assert response.data["labels"][code][str(selected)]["title"] == title
    # Knowing a ticket ID does not expose its labels to someone who cannot read it.
    hidden = client_for(org["outsider"]).get(f'/api/workspaces/{org["workspace"].slug}/engine/surfaces/ticket/values/', {
        "ids": identifier, "columns": ",".join(expected), "include_labels": "true",
    })
    assert hidden.status_code == 200 and hidden.data == {"values": {}, "labels": {}}


def test_reference_queries_are_batched_and_title_acl_is_preserved(org):
    root, identifier, expected = reference_setup(org)
    endpoint = f'/api/workspaces/{org["workspace"].slug}/engine/surfaces/ticket/values/'
    admin = client_for(org["admin"])
    identifiers = [identifier]
    for index in range(5):
        response = admin.post(f'/api/workspaces/{org["workspace"].slug}/engine/entities/ticket/records/', {
            "subtype": "ticket-other", "values": {"title": f"Batch {index}",
            "ticket_assignees": [str(org["employee"].pk)], **{code: value[0] for code, value in expected.items() if code != "ticket_assignees"}},
        }, format="json")
        assert response.status_code == 201, response.data
        identifiers.append(str(response.data["id"]))
    member = client_for(org["employee"])
    with CaptureQueriesContext(connection) as single:
        one = member.get(endpoint, {"ids": identifier, "columns": ",".join(expected), "include_labels": "true"})
    with CaptureQueriesContext(connection) as many:
        several = member.get(endpoint, {"ids": ",".join(identifiers), "columns": ",".join(expected), "include_labels": "true"})
    assert one.status_code == several.status_code == 200
    assert len(several.data["values"]) == 6 and len(many) <= len(single) + 3, (len(single), len(many))
    target = EntityType.objects.get(workspace=org["workspace"], code="city-ref")
    form = FormLayout.objects.get(entity=target)
    layout = deepcopy(form.published.schema)
    layout["sections"][0]["bindings"][0]["view_roles"] = [str(org["admin"].organization_roles.first().role_id)]
    publish(admin, org["workspace"], target, layout)
    limited = member.get(endpoint, {"ids": identifier, "columns": ",".join(expected), "include_labels": "true"})
    assert limited.status_code == 200 and "city-ref" not in limited.data["labels"]
    assert "شهرداری مرکزی" not in str(limited.data)


@pytest.mark.parametrize("present", [False, True])
@pytest.mark.parametrize("receiver", ["ticket_assignees", "assignee"])
def test_workflow_uses_published_form_and_removal_does_not_leave_hidden_receiver_requirement(org, present, receiver):
    workspace, admin = org["workspace"], client_for(org["admin"])
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-administrative")
    bindings = [{"field": "title", "source": "name", "required": True}, {"field": "ticket_state", "source": "work_status"}]
    if present:
        bindings.append({"field": receiver, **({"source": "assignee_ids"} if receiver == "ticket_assignees" else {})})
    publish(admin, workspace, subtype, {"independent": True, "sections": [{"id": "main", "bindings": bindings}]})
    # An old route references the alternative receiver code, not the current binding.
    old_receiver = "assignee" if receiver == "ticket_assignees" else "ticket_assignees"
    graph = {"steps": [
        {"code": "start", "title": "بررسی", "type": "start", "status_code": "review",
         "required_fields": [old_receiver], "editable_fields": [old_receiver], "assignee": {"type": "record_field", "field": old_receiver}},
        {"code": "end", "title": "پایان", "type": "end", "status_code": "done"},
    ], "transitions": [{"code": "finish", "from": "start", "to": "end", "kind": "end", "label": "پایان"}]}
    original = deepcopy(graph)
    definition = SimpleNamespace(entity=root, subtype=subtype, workspace=workspace, settings={})
    normalized = workflows.form_graph(definition, graph)
    assert graph == original
    required = present and workflows.entity_fields(root, subtype)[receiver]["config"].get("required")
    assert normalized["steps"][0]["required_fields"] == ([receiver] if required else [])
    assert normalized["steps"][0]["assignee"] == ({"type": "record_field", "field": receiver} if present else {"type": "none"})
    assert not workflows.validate_graph(definition, graph)
    base = f"/api/workspaces/{workspace.slug}/"
    response = admin.post(base + "workflows/definitions/", {"entity": root.code, "subtype": subtype.code, "title": "Form controlled route", "graph": graph}, format="json")
    assert response.status_code == 201, response.data
    version_id = response.data["versions"][0]["id"]
    published = admin.post(base + f"workflows/versions/{version_id}/publish/", {}, format="json")
    assert published.status_code == 200, published.data
    values = {"title": "No hardcoded receiver"}
    if present:
        values[receiver] = [str(org["employee"].pk)] if receiver == "ticket_assignees" else str(org["employee"].pk)
    created = client_for(org["employee"]).post(base + "engine/entities/ticket/records/", {"subtype": subtype.code, "values": values}, format="json")
    assert created.status_code == 201, created.data
    instance = WorkflowInstance.objects.get(entity=root, record_id=created.data["id"])
    assert instance.status == "running" and not instance.error_message
    run = instance.step_runs.get(step_code="start")
    assert run.assignee_id == (org["employee"].pk if present else None)
    assert not workflows.missing_required(instance, original["steps"][0], created.data["values"])
    assert IssueAssignee.objects.filter(issue_id=created.data["id"]).exists() is present
    if present:
        # A published, running version must also tolerate a later form removal.
        publish(admin, workspace, subtype, {"independent": True, "sections": [{"id": "main", "bindings": bindings[:-1]}]})
        assert not workflows.missing_required(instance, original["steps"][0], {})
        advanced = client_for(org["employee"]).post(base + f"workflows/runs/{instance.pk}/transition/", {
            "revision": instance.revision, "transition": "finish",
        }, format="json")
        assert advanced.status_code == 200, advanced.data


def test_conditional_relation_projection_keeps_other_column_aliases_and_hides_values(org):
    from plane.db.models import Issue

    root, identifier, expected = reference_setup(org)
    admin, workspace = client_for(org["admin"]), org["workspace"]
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-other")
    layout = deepcopy(FormLayout.objects.get(entity=subtype).published.schema)
    next(binding for binding in layout["sections"][0]["bindings"] if binding["field"] == "city-ref")["visible_if"] = {
        "field": "title", "op": "eq", "value": "Visible work",
    }
    publish(admin, workspace, subtype, layout)
    endpoint = f"/api/workspaces/{workspace.slug}/engine/surfaces/ticket/values/"
    params = {"ids": identifier, "columns": "city-ref,title", "include_labels": "true"}
    member = client_for(org["employee"])
    shown = member.get(endpoint, params)
    assert shown.status_code == 200 and shown.data["values"][identifier]["title"] == "Visible work"
    assert shown.data["labels"]["city-ref"][expected["city-ref"][0]]["title"] == expected["city-ref"][1]
    Issue.all_objects.filter(pk=identifier).update(name="Hidden relation")
    hidden = member.get(endpoint, params)
    assert hidden.status_code == 200 and hidden.data["values"][identifier]["title"] == "Hidden relation"
    assert not hidden.data["values"][identifier].get("city-ref")
    assert "city-ref" not in hidden.data["labels"]


def test_unknown_workflow_field_has_actionable_persian_error(org):
    root = EntityType.objects.get(workspace=org["workspace"], code="ticket")
    definition = SimpleNamespace(entity=root, subtype=None, workspace=org["workspace"], settings={})
    graph = {"steps": [{"code": "start", "title": "بررسی مدیر", "type": "start", "status_code": "review", "required_fields": ["not_a_field"]}], "transitions": []}
    message = next(issue["message"] for issue in workflows.validate_graph(definition, graph) if "not_a_field" in issue["message"])
    assert "بررسی مدیر" in message and "بردارید" in message and "فرم منتشرشده" in message


@pytest.mark.parametrize("receiver", ["ticket_assignees", "assignee"])
def test_empty_optional_receiver_does_not_fail_workflow_or_assign_someone_implicitly(org, receiver):
    workspace, admin = org["workspace"], client_for(org["admin"])
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-administrative")
    binding = {"field": receiver, "required": False}
    if receiver == "ticket_assignees":
        binding["source"] = "assignee_ids"
    layout = {"independent": True, "sections": [{"id": "main", "bindings": [
        {"field": "title", "source": "name", "required": True},
        {"field": "ticket_state", "source": "work_status"}, binding,
    ]}]}
    publish(admin, workspace, subtype, layout)
    graph = {"steps": [
        {"code": "start", "title": "ثبت", "type": "start", "status_code": "review", "assignee": {"type": "subject"}},
        {"code": "review", "title": "بررسی", "type": "normal", "status_code": "review",
         "required_fields": [receiver], "assignee": {"type": "record_field", "field": receiver}},
        {"code": "end", "title": "پایان", "type": "end", "status_code": "done"},
    ], "transitions": [
        {"code": "submit", "from": "start", "to": "review", "kind": "advance", "label": "ارسال"},
        {"code": "finish", "from": "review", "to": "end", "kind": "end", "label": "پایان"},
    ]}
    base = f"/api/workspaces/{workspace.slug}/"
    definition = admin.post(base + "workflows/definitions/", {
        "entity": root.code, "subtype": subtype.code, "title": "Optional form receiver", "graph": graph,
    }, format="json")
    assert definition.status_code == 201, definition.data
    version_id = definition.data["versions"][0]["id"]
    assert admin.post(base + f"workflows/versions/{version_id}/publish/", {}, format="json").status_code == 200
    member = client_for(org["employee"])
    created = member.post(base + "engine/entities/ticket/records/", {
        "subtype": subtype.code, "values": {"title": "No receiver selected"},
    }, format="json")
    assert created.status_code == 201, created.data
    instance = WorkflowInstance.objects.get(entity=root, record_id=created.data["id"])
    advanced = member.post(base + f"workflows/runs/{instance.pk}/transition/", {
        "revision": instance.revision, "transition": "submit",
    }, format="json")
    assert advanced.status_code == 200, advanced.data
    instance.refresh_from_db()
    assert instance.current_step == "review" and instance.status == "running" and not instance.error_message
    assert instance.step_runs.get(step_code="review").assignee_id is None
    assert not workflows.missing_required(instance, graph["steps"][1], {})
    assert not IssueAssignee.objects.filter(issue_id=created.data["id"]).exists()
    # Mandatory input configuration is still enforced by the form itself.
    binding["required"] = True
    publish(admin, workspace, subtype, layout)
    rejected = member.post(base + "engine/entities/ticket/records/", {
        "subtype": subtype.code, "values": {"title": "Explicitly required by designer"},
    }, format="json")
    assert rejected.status_code == 400 and receiver in str(rejected.data)


def test_permission_cache_is_shared_only_inside_one_read_request(org):
    from plane.app.services import access_control

    original = access_control.get_effective_permissions
    for _ in range(2):
        token = schema_request_cache.set({})
        try:
            with patch.object(access_control, "get_effective_permissions", wraps=original) as effective:
                assert has_permission(org["employee"], org["workspace"], "Issue.View")
                assert has_permission(org["employee"], org["workspace"].slug, "Issue.View", request=SimpleNamespace())
                assert not has_permission(org["outsider"], org["workspace"], "User.Delete")
                assert effective.call_count == 2
        finally:
            schema_request_cache.reset(token)
