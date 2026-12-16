"""Published defaults must be selected by the form and persisted by real creation."""

from copy import deepcopy
import importlib

import pytest
from django.apps import apps

from plane.db.models import (
    EntityType,
    FormLayout,
    FormVersion,
    LookupValue,
    Project,
    ProjectMember,
    State,
    Issue,
    Workspace,
    FieldDefinition,
)
from .test_entity_engine import engine, endpoint
from .test_unit_manager_followup import publish

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def configured(engine, default="inherited"):
    workspace, actor, client = engine
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    subtype = EntityType.objects.get(workspace=workspace, code="ticket-other")
    layout = {
        "independent": True,
        "sections": [
            {
                "id": "main",
                "bindings": [
                    {"field": "title", "source": "name", "required": True},
                    {"field": "project", "source": "project_id"},
                    {
                        "field": "ticket_state",
                        "source": "work_status",
                        **({} if default == "inherited" else {"default": default}),
                    },
                ],
            }
        ],
    }
    publish(client, workspace, subtype, layout)
    return root, subtype


@pytest.mark.parametrize("kind", ["catalog", "binding", "builtin"])
def test_status_default_is_exposed_and_used_when_the_form_creates_a_ticket(engine, kind):
    workspace, actor, client = engine
    selected = "queued" if kind in {"catalog", "binding"} else "todo"
    if kind == "catalog":
        LookupValue.objects.filter(category__workspace=workspace, category__code="task-status").update(is_default=False)
        LookupValue.objects.filter(category__workspace=workspace, category__code="task-status", code=selected).update(
            is_default=True
        )
    root, subtype = configured(engine, selected if kind == "binding" else "inherited")
    schema = client.get(endpoint(workspace, "entities/ticket/schema/"), {"subtype": subtype.code})
    assert schema.status_code == 200
    assert schema.data["defaults"]["ticket_state"] == selected
    created = client.post(
        endpoint(workspace, "entities/ticket/records/"),
        {"subtype": subtype.code, "values": {"title": "Default status"}},
        format="json",
    )
    assert created.status_code == 201, created.data
    assert created.data["values"]["ticket_state"] == selected
    assert Issue.objects.get(pk=created.data["id"]).status == selected


def test_project_default_maps_to_that_projects_state_and_excludes_other_workspaces(engine):
    workspace, actor, client = engine
    configured(engine, "todo")
    projects = []
    for index in range(2):
        project = Project.objects.create(workspace=workspace, name=f"Visible {index}", identifier=f"DEF{index}")
        ProjectMember.objects.create(workspace=workspace, project=project, member=actor, role=20)
        state = State.objects.create(workspace=workspace, project=project, name="باز", group="unstarted", default=True)
        projects.append((project, state))
    schema = client.get(endpoint(workspace, "entities/ticket/schema/"), {"subtype": "ticket-other"}).data
    field = next(field for field in schema["fields"] if field["code"] == "ticket_state")
    foreign = Workspace.objects.create(name="Other workspace", slug="foreign-status-default", owner=actor)
    foreign_project = Project.objects.create(workspace=foreign, name="Foreign", identifier="FRGN")
    State.objects.create(workspace=foreign, project=foreign_project, name="باز", group="unstarted")
    fresh = client.get(endpoint(workspace, "entities/ticket/schema/"), {"subtype": "ticket-other"}).data
    fresh_field = next(field for field in fresh["fields"] if field["code"] == "ticket_state")
    assert str(foreign_project.id) not in fresh_field["config"]["scope_defaults"]
    for project, state in projects:
        assert field["config"]["scope_defaults"][str(project.id)] == str(state.id)
        response = client.post(
            endpoint(workspace, "entities/ticket/records/"),
            {
                "subtype": "ticket-other",
                "values": {"title": "Scoped default", "project": str(project.id), "ticket_state": "todo"},
            },
            format="json",
        )
        assert response.status_code == 201, response.data
        assert Issue.objects.get(pk=response.data["id"]).state_id == state.id


def test_explicit_empty_default_does_not_inherit_the_catalog_in_the_schema(engine):
    workspace, _, client = engine
    configured(engine, None)
    schema = client.get(endpoint(workspace, "entities/ticket/schema/"), {"subtype": "ticket-other"}).data
    assert schema["defaults"]["ticket_state"] is None
    assert (
        "scope_defaults" not in next(field for field in schema["fields"] if field["code"] == "ticket_state")["config"]
    )


def test_migration_preserves_retired_open_default_without_reactivating_old_option(engine):
    workspace, _, _ = engine
    active = LookupValue.objects.get(category__workspace=workspace, category__code="task-status", code="todo")
    LookupValue.objects.filter(category=active.category).update(is_default=False)
    old = LookupValue.objects.create(
        category=active.category, code="retired-open", title="باز", is_active=False, is_default=True
    )
    migration = importlib.import_module("plane.db.migrations.0194_restore_retired_status_default")
    migration.repair(apps, None)
    migration.repair(apps, None)
    active.refresh_from_db()
    old.refresh_from_db()
    assert active.is_default and not old.is_default and not old.is_active


def test_library_default_is_inherited_and_form_binding_overrides_it(engine):
    workspace, _, client = engine
    library = FieldDefinition.objects.get(workspace=workspace, code="ticket_state")
    library.config = {**library.config, "default": "review"}
    library.save()
    configured(engine)
    assert (
        client.get(endpoint(workspace, "entities/ticket/schema/"), {"subtype": "ticket-other"}).data["defaults"][
            "ticket_state"
        ]
        == "review"
    )
    configured(engine, "queued")
    assert (
        client.get(endpoint(workspace, "entities/ticket/schema/"), {"subtype": "ticket-other"}).data["defaults"][
            "ticket_state"
        ]
        == "queued"
    )


def test_lookup_default_cannot_point_to_an_inactive_option_and_deactivation_clears_flag(engine):
    workspace, _, client = engine
    option = LookupValue.objects.get(category__workspace=workspace, category__code="task-status", code="todo")
    response = client.patch(
        endpoint(workspace, f"definitions/values/{option.id}/"), {"is_default": True, "is_active": False}, format="json"
    )
    assert response.status_code == 400 and "is_default" in response.data
    LookupValue.objects.filter(category=option.category).update(is_default=False)
    LookupValue.objects.filter(pk=option.pk).update(is_default=True)
    response = client.patch(
        endpoint(workspace, f"definitions/values/{option.id}/"), {"is_active": False}, format="json"
    )
    assert response.status_code == 200, response.data
    option.refresh_from_db()
    assert not option.is_default and not option.is_active
