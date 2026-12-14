"""Names in native table cells, configurable defaults and reachable dedicated workflows."""
from copy import deepcopy
from importlib import import_module
from types import SimpleNamespace

import pytest
from django.apps import apps
from django.db import connection

from plane.db.models import EntityType, FieldDefinition, FormLayout, Issue
from .test_entity_engine import engine, make_entity, create_record
from .test_unit_manager_followup import publish
from .test_ticket_five import org, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("surface", ["ticket", "task"])
def test_native_table_options_resolve_actual_customer_subsystem_and_receiver_names(engine, surface):
    workspace, actor, client = engine
    actor.first_name, actor.last_name = "گیرنده", "آزمایشی"
    actor.save(update_fields=["first_name", "last_name"])
    bindings = []
    expected = {}
    for code, title in (("municipality", "شهرداری مرکزی"), ("subsystem", "زیرسیستم مالی")):
        target, _ = make_entity(engine, code=code)
        row = create_record(engine, target, {"title": title})
        field = FieldDefinition.objects.create(
            workspace=workspace, code=f"linked_{code}", title=title, kind="relation", relation_entity=target,
        )
        bindings.append({"field": field.code})
        expected[field.code] = (row["id"], title)
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    layout = deepcopy(FormLayout.objects.get(entity=root).published.schema)
    layout["sections"][0]["bindings"].extend(bindings)
    publish(client, workspace, root, layout)
    expected["ticket_assignees"] = (str(actor.pk), "گیرنده آزمایشی")
    for field, (identifier, title) in expected.items():
        response = client.get(
            f"/api/workspaces/{workspace.slug}/engine/surfaces/{surface}/options/{field}/",
            {"selected": identifier, "resolve": "true"},
        )
        assert response.status_code == 200, response.data
        assert [(row["id"], row["title"]) for row in response.data["results"]] == [(identifier, title)]


@pytest.mark.parametrize("project_ticket", [False, True])
def test_status_constant_default_is_listed_published_and_used_during_creation(engine, project_ticket):
    workspace, _, client = engine
    base = f"/api/workspaces/{workspace.slug}/engine/"
    options = client.get(base + "condition-options/ticket_state/")
    assert options.status_code == 200 and "review" in {row["id"] for row in options.data["results"]}
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    layout = deepcopy(FormLayout.objects.get(entity=root).published.schema)
    for section in layout["sections"]:
        for binding in section["bindings"]:
            if binding["field"] == "ticket_state":
                binding["default"] = "review"
    publish(client, workspace, root, layout)
    schema = client.get(base + "entities/ticket/schema/")
    assert schema.status_code == 200 and schema.data["defaults"]["ticket_state"] == "review"
    values = {"title": "Configured status"}
    state = None
    if project_ticket:
        from plane.db.models import Project, State

        project = Project.objects.create(workspace=workspace, name="Status defaults", identifier="DFT")
        state = State.objects.create(workspace=workspace, project=project, name="در دست بررسی", group="started")
        values["project"] = str(project.pk)
    created = client.post(base + "entities/ticket/records/", {"values": values}, format="json")
    assert created.status_code == 201, created.data
    issue = Issue.objects.get(pk=created.data["id"])
    if project_ticket:
        assert issue.state_id == state.id
    else:
        assert issue.status == "review"


def test_leave_workflow_is_reachable_without_exposing_generic_crud(engine):
    workspace, _, client = engine
    base = f"/api/workspaces/{workspace.slug}/"
    normal = client.get(base + "engine/catalog/")
    designer = client.get(base + "engine/catalog/", {"designer": "true"})
    assert "leave_request" not in {row["code"] for row in normal.data["entities"]}
    assert "leave_request" in {row["code"] for row in designer.data["entities"]}
    navigation = client.get(base + "navigation/")
    page = next(row for row in navigation.data["design_pages"] if row["code"] == "leave_request")
    assert page["path"] == "/leave-requests"
    assert "leave_request" not in {row["code"] for row in navigation.data["entities"]}
    assert client.get(base + "engine/entities/leave_request/records/").status_code == 404
    created = client.post(base + "workflows/definitions/", {
        "entity": "leave_request", "title": "Custom leave approvals", "kind": "standard",
    }, format="json")
    assert created.status_code == 201, created.data
    version = created.data["versions"][0]
    published = client.post(base + f"workflows/versions/{version['id']}/publish/", {}, format="json")
    assert published.status_code == 200, published.data
    meta = client.get(base + "workflows/meta/")
    target = next(row for row in meta.data["support_matrix"] if row["code"] == "leave_request")
    assert target["design_targets"][0]["code"] == "leave_request"


def test_correspondence_coverage_links_to_real_type_and_publishes_its_route(engine):
    workspace, _, client = engine
    from plane.db.models import LookupCategory, LookupValue

    category = LookupCategory.objects.create(workspace=workspace, code="request-state", title="وضعیت درخواست")
    for code in ("draft", "approved"):
        LookupValue.objects.create(category=category, code=code, title=code)
    entity, _ = make_entity(engine, code="internal-letter", fields=[{
        "code": "letter_state", "title": "وضعیت", "kind": "select", "lookup": category, "config": {"lookup_codes": True},
    }])
    entity.view_settings = {"internal_correspondence": True, "navigation_category": "correspondence"}
    entity.save()
    base = f"/api/workspaces/{workspace.slug}/workflows/"
    meta = client.get(base + "meta/")
    aggregate = next(row for row in meta.data["support_matrix"] if row["code"] == "internal_correspondence")
    assert aggregate["design_targets"] == [{"code": entity.code, "title": entity.title}]
    created = client.post(base + "definitions/", {
        "entity": entity.code, "title": "Letter approval", "settings": {"status_field": "letter_state"},
    }, format="json")
    assert created.status_code == 201, created.data
    version = created.data["versions"][0]
    published = client.post(base + f"versions/{version['id']}/publish/", {}, format="json")
    assert published.status_code == 200, published.data


@pytest.mark.parametrize("recipient", [True, False])
@pytest.mark.parametrize("recipient_field", ["ticket_assignees", "assignee"])
def test_restored_recipient_and_published_workflow_can_create_and_advance(org, recipient, recipient_field):
    from plane.db.models import IssueAssignee, WorkflowInstance

    workspace = org["workspace"]
    admin, member = client_for(org["admin"]), client_for(org["employee"])
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-administrative")
    layout = {"independent": True, "sections": [{"id": "main", "columns": 2, "bindings": [
        {"field": "title", "source": "name", "required": True},
        {"field": "ticket_state", "source": "work_status"},
    ]}]}
    if recipient_field == "assignee":
        layout["sections"][0]["bindings"].append({"field": "assignee", "required": False, "hidden": True})
    publish(admin, workspace, subtype, layout)
    form = FormLayout.objects.get(entity=subtype)
    old_version = form.published
    migration = import_module("plane.db.migrations.0189_restore_work_form_recipients")
    migration.restore_recipients(apps, SimpleNamespace(connection=connection))
    form.refresh_from_db()
    assert form.published_id != old_version.id
    old_version.refresh_from_db()
    assert old_version.schema == layout
    if not recipient:
        # A future designer removal stays removed; bootstrap does not restore it.
        removed = deepcopy(layout)
        removed["sections"][0]["bindings"] = [binding for binding in removed["sections"][0]["bindings"] if binding["field"] != "assignee"]
        publish(admin, workspace, subtype, removed)
        from plane.app.services.entity_schema import initialize_engine
        initialize_engine(workspace)
    rule = {"type": "record_field", "field": recipient_field} if recipient else {"type": "subject"}
    graph = {"steps": [
        {"code": "start", "title": "Review", "type": "start", "status_code": "review", "assignee": rule},
        {"code": "end", "title": "Complete", "type": "end", "status_code": "done", "assignee": {"type": "none"}},
    ], "transitions": [{"code": "finish", "from": "start", "to": "end", "kind": "end", "label": "Finish"}]}
    base = f"/api/workspaces/{workspace.slug}/"
    definition = admin.post(base + "workflows/definitions/", {
        "entity": root.code, "subtype": subtype.code, "title": "Recipient workflow", "graph": graph,
    }, format="json")
    assert definition.status_code == 201, definition.data
    version = definition.data["versions"][0]
    published = admin.post(base + f"workflows/versions/{version['id']}/publish/", {}, format="json")
    assert published.status_code == 200, published.data
    values = {"title": "Restored recipient with workflow"}
    if recipient:
        values[recipient_field] = [str(org["employee"].id)] if recipient_field == "ticket_assignees" else str(org["employee"].id)
    created = member.post(base + "engine/entities/ticket/records/", {
        "subtype": subtype.code, "values": values,
    }, format="json")
    assert created.status_code == 201, created.data
    instance = WorkflowInstance.objects.get(entity=root, record_id=created.data["id"])
    assert instance.status == "running" and not instance.error_message
    run = instance.step_runs.get(step_code="start")
    assert run.assignee_id == org["employee"].id
    assert IssueAssignee.objects.filter(issue_id=created.data["id"]).exists() is recipient
    advanced = member.post(base + f"workflows/runs/{instance.id}/transition/", {
        "revision": instance.revision, "transition": "finish",
    }, format="json")
    assert advanced.status_code == 200, advanced.data
    instance.refresh_from_db()
    assert instance.status == "completed" and not instance.error_message
