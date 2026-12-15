"""Published defaults, workflow ownership and scoped catalog choices agree end to end."""

import pytest

from plane.app.services.production_deadline import production_recipients
from plane.db.models import EntityType, FieldDefinition, Issue, IssueAssignee, OrganizationUnit, OrganizationUnitMember, WorkflowInstance
from .test_ticket_five import org, client_for, ticket
from .test_entity_engine import engine, make_entity, create_record
from .test_unit_manager_followup import publish
from .test_workflow_missing_inputs import setup_route
from .test_project_scoped_relations import scoped, options, save
from .test_relation_completion import relation

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def configure_form(org, recipient=None, extra=()):
    workspace = org["workspace"]
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-other")
    fields = [{"field": "title", "source": "name", "required": True}]
    if recipient is not None:
        fields.append({"field": "ticket_assignees", "source": "assignee_ids", "required": False, **recipient})
    fields.extend(extra)
    publish(client_for(org["admin"]), workspace, subtype, {"independent": True, "sections": [{"id": "main", "bindings": fields}]})
    return root, subtype


def base(org):
    return f'/api/workspaces/{org["workspace"].slug}/'


@pytest.mark.parametrize("default_kind", ["binding", "library", "dynamic"])
def test_configured_recipient_default_is_stored_in_every_read_surface(org, default_kind):
    recipient = org["colleague"] if default_kind != "dynamic" else org["employee"]
    settings = {"default": [str(recipient.pk)]}
    if default_kind == "dynamic":
        settings = {"default": {"dynamic": "current_user"}}
    binding = settings if default_kind != "library" else {}
    if default_kind == "library":
        field = FieldDefinition.objects.get(workspace=org["workspace"], code="ticket_assignees")
        field.config = {**field.config, **settings}
        field.save()
    configure_form(org, binding)
    sender = client_for(org["employee"])
    response = sender.post(base(org) + "engine/entities/ticket/records/", {
        "subtype": "ticket-other", "values": {"title": "Configured recipient"},
    }, format="json")
    assert response.status_code == 201, response.data
    identifier = response.data["id"]
    assert response.data["values"]["ticket_assignees"] == [str(recipient.pk)]
    assert list(IssueAssignee.objects.filter(issue_id=identifier).values_list("assignee_id", flat=True)) == [recipient.pk]
    reader = client_for(recipient)
    mine = reader.get(base(org) + "tasks/")
    assert mine.status_code == 200 and str(identifier) in {str(row["id"]) for row in mine.data}
    listed = client_for(org["admin"]).get(base(org) + "engine/entities/ticket/records/")
    assert str(identifier) in {str(row["id"]) for row in listed.data["results"]}
    table = reader.get(base(org) + "engine/surfaces/ticket/values/", {"ids": identifier, "columns": "ticket_assignees", "include_labels": "true"})
    assert table.status_code == 200 and table.data["values"][str(identifier)]["ticket_assignees"] == [str(recipient.pk)]
    assert str(recipient.pk) in table.data["labels"]["ticket_assignees"]


def test_explicit_empty_selection_and_removed_input_do_not_apply_recipient_defaults(org):
    configure_form(org, {"default": [str(org["colleague"].pk)]})
    sender = client_for(org["employee"])
    for remove in (False, True):
        if remove:
            configure_form(org)
        values = {"title": "No receiver"}
        if not remove:
            values["ticket_assignees"] = []
        response = sender.post(base(org) + "engine/entities/ticket/records/", {"subtype": "ticket-other", "values": values}, format="json")
        assert response.status_code == 201, response.data
        assert not IssueAssignee.objects.filter(issue_id=response.data["id"]).exists()


@pytest.mark.parametrize("unit_name", ["توسعه", "تولید", "توسعه و تولید", "Development", "Production", "توليد"])
def test_default_production_recipient_requires_duration_at_creation(org, unit_name):
    unit = OrganizationUnit.objects.create(workspace=org["workspace"], title=unit_name)
    OrganizationUnitMember.objects.create(unit=unit, user=org["colleague"])
    assert org["colleague"].pk in production_recipients(org["workspace"])
    configure_form(org, {"default": [str(org["colleague"].pk)]})
    sender = client_for(org["employee"])
    payload = {"subtype": "ticket-other", "values": {"title": "Production default"}}
    invalid = sender.post(base(org) + "engine/entities/ticket/records/", payload, format="json")
    assert invalid.status_code == 400 and "target_duration" in invalid.data
    valid = sender.post(base(org) + "engine/entities/ticket/records/", {**payload, "target_duration": {"days": 1, "hours": 2}}, format="json")
    assert valid.status_code == 201, valid.data


def test_workflow_assignment_updates_native_receiver_and_my_tasks(org):
    bindings = [{"field": "title", "source": "name", "required": True}, {"field": "ticket_assignees", "source": "assignee_ids", "default": [str(org["colleague"].pk)]}]
    prefix, root, subtype, _, _ = setup_route(org, "ticket-other", bindings, recipient="ticket_assignees")
    sender = client_for(org["employee"])
    created = sender.post(prefix + "engine/entities/ticket/records/", {"subtype": subtype.code, "values": {"title": "Workflow receiver"}}, format="json")
    assert created.status_code == 201, created.data
    identifier = created.data["id"]
    # The sender's start step must preserve the published default recipient.
    assert created.data["values"]["ticket_assignees"] == [str(org["colleague"].pk)]
    instance = WorkflowInstance.objects.get(record_id=identifier)
    moved = sender.post(prefix + f"workflows/runs/{instance.pk}/transition/", {"revision": instance.revision, "transition": "submit"}, format="json")
    assert moved.status_code == 200, moved.data
    instance.refresh_from_db()
    reassigned = client_for(org["admin"]).post(prefix + f"workflows/runs/{instance.pk}/reassign/", {
        "revision": instance.revision, "user": str(org["delegate"].pk), "reason": "Different workflow recipient",
    }, format="json")
    assert reassigned.status_code == 200, reassigned.data
    assert set(IssueAssignee.objects.filter(issue_id=identifier).values_list("assignee_id", flat=True)) == {org["delegate"].pk}
    mine = client_for(org["delegate"]).get(prefix + "tasks/")
    assert str(identifier) in {str(row["id"]) for row in mine.data}
    detail = client_for(org["delegate"]).get(prefix + f"engine/entities/ticket/records/{identifier}/")
    assert detail.status_code == 200 and detail.data["values"]["ticket_assignees"] == [str(org["delegate"].pk)]
    summary = client_for(org["delegate"]).get(prefix + f"engine/entities/ticket/records/{identifier}/summary/")
    assert summary.status_code == 200, summary.data
    assert next(field for field in summary.data["fields"] if field["field"] == "ticket_assignees")["value"] == [str(org["delegate"].pk)]


@pytest.mark.parametrize("production,step_minutes,instance_minutes", [(False, None, None), (True, None, None), (True, 120, None), (True, None, 180)])
def test_automatic_workflow_recipient_is_native_and_requires_a_production_budget(org, production, step_minutes, instance_minutes):
    root, subtype = configure_form(org, {})
    if production:
        unit = OrganizationUnit.objects.create(workspace=org["workspace"], title="توسعه")
        OrganizationUnitMember.objects.create(unit=unit, user=org["colleague"])
    graph = {"steps": [
        {"code": "start", "title": "ثبت", "type": "start", "status_code": "todo", "assignee": {"type": "subject"}},
        {"code": "review", "title": "بررسی", "type": "normal", "status_code": "review", "assignee": {"type": "user", "user_id": str(org["colleague"].pk)}, **({"target_minutes": step_minutes} if step_minutes else {})},
        {"code": "end", "title": "پایان", "type": "end", "status_code": "done"},
    ], "transitions": [
        {"code": "submit", "from": "start", "to": "review", "kind": "advance", "auto": True},
        {"code": "finish", "from": "review", "to": "end", "kind": "end"},
    ]}
    admin = client_for(org["admin"])
    definition = admin.post(base(org) + "workflows/definitions/", {"entity": root.code, "subtype": subtype.code, "title": "Native workflow receiver", "graph": graph,
        **({"settings": {"instance_target_minutes": instance_minutes}} if instance_minutes else {})}, format="json")
    assert definition.status_code == 201, definition.data
    version_id = definition.data["versions"][0]["id"]
    applied = admin.post(base(org) + f"workflows/versions/{version_id}/publish/", {}, format="json")
    assert applied.status_code == 200, applied.data
    before = Issue.objects.count()
    created = client_for(org["employee"]).post(base(org) + "engine/entities/ticket/records/", {"subtype": subtype.code, "values": {"title": "Automatic receiver"}}, format="json")
    if production and not (step_minutes or instance_minutes):
        assert created.status_code == 400 and "target_duration" in created.data
        assert Issue.objects.count() == before
        return
    assert created.status_code == 201, created.data
    assert created.data["values"]["ticket_assignees"] == [str(org["colleague"].pk)]
    assert Issue.objects.get(pk=created.data["id"]).target_minutes == (step_minutes or instance_minutes)
    instance = WorkflowInstance.objects.get(record_id=created.data["id"])
    assert instance.step_runs.get(status="active").entry_values["ticket_assignees"] == [str(org["colleague"].pk)]
    mine = client_for(org["colleague"]).get(base(org) + "tasks/")
    assert str(created.data["id"]) in {str(row["id"]) for row in mine.data}


@pytest.mark.parametrize("shared", [False, True])
def test_catalog_choices_can_be_shared_without_granting_destination_browse(org, shared):
    engine = (org["workspace"], org["admin"], client_for(org["admin"]))
    target, _ = make_entity(engine, code="municipality-directory")
    destination = create_record(engine, target, {"title": "شهرداری مرکزی"})
    target.record_permissions = {"view": "FormDesigner.Access"}
    target.save(update_fields=["record_permissions", "updated_at"])
    field = FieldDefinition.objects.create(workspace=org["workspace"], code="city-choice", title="شهرداری", kind="relation", relation_entity=target,
        config={"reference_scope": "workspace"} if shared else {})
    configure_form(org, extra=[{"field": field.code}])
    member = client_for(org["employee"])
    options = member.get(base(org) + f"engine/entities/ticket/options/{field.code}/", {"subtype": "ticket-other"})
    if not shared:
        assert options.status_code == 403
        return
    assert options.status_code == 200 and options.data["results"] == [{"id": str(destination["id"]), "title": "شهرداری مرکزی"}]
    # Selecting a catalog title does not expose the directory's records or data.
    directory = member.get(base(org) + f"engine/entities/{target.code}/records/")
    assert directory.status_code == 403
    created = member.post(base(org) + "engine/entities/ticket/records/", {
        "subtype": "ticket-other", "values": {"title": "Scoped choice", field.code: destination["id"]},
    }, format="json")
    assert created.status_code == 201, created.data
    assert created.data["values"][field.code] == destination["id"]
    read = member.get(base(org) + f'engine/entities/ticket/records/{created.data["id"]}/')
    assert read.status_code == 200 and read.data["values"][field.code] == destination["id"]


def test_shared_reference_catalog_preserves_project_dependency_and_server_validation(scoped):
    _, _, _, _, _, rule, projects, children = scoped
    field = rule.right_field
    field.config = {**field.config, "reference_scope": "workspace"}
    field.save()
    assert options(scoped)["results"] == []
    assert {row["id"] for row in options(scoped, parent=str(projects[0].pk))["results"]} == {children[0]["id"]}
    assert options(scoped, parent=str(projects[0].pk), selected=children[1]["id"], resolve="true")["results"] == []
    invalid = save(scoped, projects[0], [children[1]["id"]])
    assert invalid.status_code == 400, invalid.data


def test_managed_relation_choice_scope_is_editable_without_changing_graph_configuration(scoped):
    workspace, _, client, _, _, rule, _, _ = scoped
    field = rule.right_field
    path = f'/api/workspaces/{workspace.slug}/engine/definitions/fields/{field.pk}/'
    allowed = client.patch(path, {"config": {**field.config, "reference_scope": "workspace"}}, format="json")
    assert allowed.status_code == 200, allowed.data
    field.refresh_from_db()
    assert field.config["reference_scope"] == "workspace"
    for protected in ({"multiple": not field.config.get("multiple")}, {"relation_id": "invalid"}):
        invalid = client.patch(path, {"config": {**field.config, **protected}}, format="json")
        assert invalid.status_code == 400, invalid.data


def test_ticket_can_store_a_managed_municipality_link_without_directory_browse_permission(org):
    engine = (org["workspace"], org["admin"], client_for(org["admin"]))
    root = EntityType.objects.get(workspace=org["workspace"], code="ticket")
    target, _ = make_entity(engine, code="managed-municipalities")
    destination = create_record(engine, target, {"title": "شهرداری مرکزی"})
    definition = relation(engine, root, target, kind="many_to_one")
    from plane.db.models import EntityRelation

    managed = EntityRelation.objects.get(pk=definition["id"])
    field = managed.left_field
    updated = engine[2].patch(base(org) + f"engine/definitions/fields/{field.pk}/", {
        "config": {**field.config, "reference_scope": "workspace"},
    }, format="json")
    assert updated.status_code == 200, updated.data
    target.record_permissions = {"view": "FormDesigner.Access"}
    target.save(update_fields=["record_permissions", "updated_at"])
    configure_form(org, extra=[{"field": field.code}])
    member = client_for(org["employee"])
    created = member.post(base(org) + "engine/entities/ticket/records/", {
        "subtype": "ticket-other", "values": {"title": "Managed catalog", field.code: destination["id"]},
    }, format="json")
    assert created.status_code == 201 and created.data["values"][field.code] == destination["id"], created.data
    assert managed.links.filter(left_id=created.data["id"], right_id=destination["id"]).exists()


@pytest.mark.parametrize("combined", [False, True])
def test_referral_uses_current_organization_and_requires_duration_only_for_production(org, combined):
    unit = OrganizationUnit.objects.create(workspace=org["workspace"], title="توسعه")
    OrganizationUnitMember.objects.create(unit=unit, user=org["colleague"])
    admin = client_for(org["admin"])
    issue = ticket(org, org["employee"])
    url = base(org) + f"tickets/{issue.pk}/refer/"
    response = admin.post(url, {"user_id": str(org["colleague"].pk), **({"set_deadline": True, "target_minutes": 0} if combined else {})}, format="json")
    assert response.status_code == 400, response.data
    assert set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)) == {org["employee"].pk}
    if combined:
        payload = {"set_deadline": True, "target_minutes": 26 * 60}
    else:
        issue.target_minutes = 26 * 60
        issue.save(update_fields=["target_minutes"])
        payload = {}
    valid = admin.post(url, {"user_id": str(org["colleague"].pk), **payload}, format="json")
    assert valid.status_code == 201, valid.data
    ordinary = ticket(org, org["employee"])
    normal = admin.post(base(org) + f"tickets/{ordinary.pk}/refer/", {"user_id": str(org["delegate"].pk)}, format="json")
    assert normal.status_code == 201, normal.data
    assert Issue.objects.get(pk=ordinary.pk).target_minutes is None
