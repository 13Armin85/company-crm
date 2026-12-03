"""A work reference to a project child must use that project's indexed edges."""

from copy import deepcopy
import json
from uuid import uuid4

import pytest

from plane.db.models import EntityType, EntityRecord, EntityRelation, FormLayout, FormVersion, Project, ProjectMember, State, Workspace
from plane.app.services.entity_schema import schema_fields
from .test_entity_engine import engine, make_entity, create_record, endpoint
from .test_relation_completion import relation

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture
def scoped(engine):
    workspace, actor, client = engine
    parent = EntityType.objects.get(workspace=workspace, code="project")
    child, _ = make_entity(engine, code="subsystem-contract")
    definition = relation(engine, child, parent, kind="many_to_one")
    rule = EntityRelation.objects.get(id=definition["id"])
    projects = []
    for index in range(3):
        project = Project.objects.create(workspace=workspace, name=f"Scope {index}", identifier=f"SC{index}")
        ProjectMember.objects.create(workspace=workspace, project=project, member=actor, role=20)
        State.objects.create(workspace=workspace, project=project, name="باز", group="unstarted", default=True)
        projects.append(project)
    children = [create_record(engine, child, {"title": f"Child {index}", rule.left_field.code: str(projects[index].id)}) for index in range(2)]
    work = EntityType.objects.get(workspace=workspace, code="ticket")
    form = FormLayout.objects.get(entity=work)
    schema = deepcopy(form.published.schema)
    # Reproduce production: the project side of the relation was reused in the work form.
    schema["sections"][0]["bindings"].append({"field": rule.right_field.code})
    form.published = FormVersion.objects.create(layout=form, number=form.versions.count() + 1, schema=schema)
    form.draft = schema
    form.save()
    return workspace, actor, client, work, child, rule, projects, children


def options(scoped, **params):
    workspace, _, client, _, _, rule, _, _ = scoped
    result = client.get(endpoint(workspace, f"entities/ticket/options/{rule.right_field.code}/"), params)
    assert result.status_code == 200, result.data
    return result.data


def save(scoped, project, ids, record=None, **extra):
    workspace, _, client, _, _, rule, _, _ = scoped
    path = endpoint(workspace, f'entities/ticket/records/{record["id"]}/' if record else "entities/ticket/records/")
    values = {"title": "Scoped work", "project": str(project.id) if project else None, rule.right_field.code: ids, **extra}
    data = {"values": values, **({"revision": record["revision"]} if record else {"subtype": "ticket-other"})}
    return client.patch(path, data, format="json") if record else client.post(path, data, format="json")


def test_schema_and_options_use_project_dependency_including_resolving(scoped):
    workspace, _, client, work, _, rule, projects, children = scoped
    schema = client.get(endpoint(workspace, "entities/ticket/schema/")).data
    field = next(field for field in schema["fields"] if field["code"] == rule.right_field.code)
    assert field["config"]["depends_on"] == "project" and field["config"]["parent_required"]
    assert "relation_id" not in field["config"]
    assert options(scoped)["results"] == []
    assert options(scoped, parent=str(projects[0].id))["results"][0]["id"] == children[0]["id"]
    assert options(scoped, parent=str(projects[1].id))["results"][0]["id"] == children[1]["id"]
    assert options(scoped, parent=str(projects[2].id))["count"] == 0
    assert options(scoped, parent=str(projects[0].id), selected=children[1]["id"], resolve="true")["results"] == []
    assert options(scoped, parent=str(uuid4()))["results"] == []
    filtered = options(scoped, parent=str(projects[0].id), filter=json.dumps({"field": "title", "op": "not_empty"}))
    assert {row["id"] for row in filtered["results"]} == {children[0]["id"]}
    library = options(scoped, parent=str(projects[0].id), library="true")
    assert {row["id"] for row in library["results"]} == {children[0]["id"]}


def test_create_edit_and_direct_api_validation_preserve_the_project_relation(scoped):
    workspace, _, client, work, _, rule, projects, children = scoped
    before = list(rule.links.order_by("id").values_list("id", "left_id", "right_id"))
    for project, ids in [(None, [children[0]["id"]]), (projects[0], [children[1]["id"]]), (projects[0], [children[0]["id"], children[1]["id"]])]:
        response = save(scoped, project, ids)
        assert response.status_code == 400, response.data
    response = save(scoped, projects[0], [children[0]["id"]])
    assert response.status_code == 201, response.data
    created = response.data
    assert created["values"][rule.right_field.code] == [children[0]["id"]]
    read = client.get(endpoint(workspace, f'entities/ticket/records/{created["id"]}/'))
    assert read.status_code == 200 and read.data["values"]["project"] == str(projects[0].id)
    resolved = options(scoped, parent=str(projects[0].id), selected=children[0]["id"], resolve="true", record=created["id"])
    assert resolved["results"][0]["title"] == "Child 0"
    invalid = save(scoped, projects[0], [children[1]["id"]], created)
    assert invalid.status_code == 400, invalid.data
    valid = save(scoped, projects[0], [children[0]["id"]], created, title="Updated work")
    assert valid.status_code == 200, valid.data
    assert list(rule.links.order_by("id").values_list("id", "left_id", "right_id")) == before
    assert "relation_id" in schema_fields(rule.right_entity)[1][rule.right_field.code]["config"]


def test_inactive_and_foreign_workspace_targets_are_not_new_choices(scoped):
    workspace, actor, _, _, _, _, projects, children = scoped
    EntityRecord.objects.filter(id=children[0]["id"]).update(is_active=False)
    assert options(scoped, parent=str(projects[0].id))["results"] == []
    assert save(scoped, projects[0], [children[0]["id"]]).status_code == 400
    foreign = Workspace.objects.create(name="Foreign", slug="foreign-subsystems", owner=actor)
    project = Project.objects.create(workspace=foreign, name="Foreign", identifier="FOR")
    assert options(scoped, parent=str(project.id))["results"] == []
    assert save(scoped, project, [children[1]["id"]]).status_code in {400, 404}


def test_reparenting_cannot_make_existing_work_inconsistent(scoped):
    workspace, _, client, _, child, rule, projects, children = scoped
    created = save(scoped, projects[0], [children[0]["id"]])
    assert created.status_code == 201, created.data
    current = client.get(endpoint(workspace, f'entities/{child.code}/records/{children[0]["id"]}/')).data
    moved = client.patch(endpoint(workspace, f'entities/{child.code}/records/{current["id"]}/'), {
        "revision": current["revision"], "values": {rule.left_field.code: str(projects[1].id)},
    }, format="json")
    assert moved.status_code == 400, moved.data
    assert rule.links.filter(left_id=children[0]["id"], right_id=projects[0].id).exists()


def test_native_issue_api_cannot_bypass_subsystem_scope(scoped):
    workspace, _, client, _, _, rule, projects, children = scoped
    url = f"/api/workspaces/{workspace.slug}/projects/{projects[0].id}/issues/"
    invalid = client.post(url, {"name": "Native invalid", "custom_fields": {rule.right_field.code: [children[1]["id"]]}}, format="json")
    assert invalid.status_code == 400 and rule.right_field.code in invalid.data, invalid.data
    valid = client.post(url, {"name": "Native valid", "custom_fields": {rule.right_field.code: [children[0]["id"]]}}, format="json")
    assert valid.status_code == 201, valid.data
    changed = client.patch(url + str(valid.data["id"]) + "/", {"custom_fields": {rule.right_field.code: [children[1]["id"]]}}, format="json")
    assert changed.status_code == 400 and rule.right_field.code in changed.data, changed.data
    project = client.get(endpoint(workspace, f'entities/project/records/{projects[0].id}/')).data
    detached = client.patch(endpoint(workspace, f'entities/project/records/{projects[0].id}/'), {
        "revision": project["revision"], "values": {rule.right_field.code: []},
    }, format="json")
    assert detached.status_code == 400 and rule.right_field.code in detached.data, detached.data
    assert rule.links.filter(left_id=children[0]["id"], right_id=projects[0].id).exists()
