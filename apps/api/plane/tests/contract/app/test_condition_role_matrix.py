"""Exercise persisted conditions through real APIs, without touching live accounts."""

import pytest
from rest_framework.test import APIClient

from plane.db.models import (
    EntityRecord,
    EntityType,
    OrganizationPermission,
    OrganizationRole,
    Project,
    ProjectMember,
    RolePermission,
    State,
    UserOrganizationRole,
    WorkflowInstance,
)
from .test_ticket_five import org as org, client_for, grant
from .test_unit_manager_followup import publish

pytestmark = [pytest.mark.django_db, pytest.mark.contract]
ACTORS = ["admin", "upper", "manager", "employee", "colleague", "outsider", "delegate"]
WORK_TYPES = [
    "ticket-support-solved",
    "ticket-bug",
    "ticket-feature",
    "ticket-update",
    "ticket-it-service",
    "ticket-other",
    "ticket-phone",
    "ticket-administrative",
]


@pytest.mark.parametrize("subtype_code", WORK_TYPES)
@pytest.mark.parametrize("project_work", [False, True])
def test_conditional_routes_for_each_work_type_scope_and_actor_category(org, subtype_code, project_work):
    workspace = org["workspace"]
    base = f"/api/workspaces/{workspace.slug}/"
    admin = client_for(org["admin"])
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    subtype = EntityType.objects.get(workspace=workspace, code=subtype_code)
    project = None
    if project_work:
        project = Project.objects.create(workspace=workspace, name="شرط پروژه", identifier="CND")
        for title, group in [
            ("باز", "unstarted"),
            ("در صف انجام", "backlog"),
            ("در دست بررسی", "started"),
            ("انجام شده", "completed"),
        ]:
            State.objects.create(workspace=workspace, project=project, name=title, group=group)
        for key in ACTORS:
            ProjectMember.objects.get_or_create(
                workspace=workspace, project=project, member=org[key], defaults={"role": 15}
            )
    bindings = [
        {"field": "title", "source": "name"},
        {"field": "ticket_state", "source": "work_status"},
        {"field": "priority"},
        {"field": "ticket_assignees", "source": "assignee_ids"},
    ]
    if project_work:
        bindings.append({"field": "project", "source": "project_id"})
    publish(admin, workspace, subtype, {"independent": True, "sections": [{"id": "main", "bindings": bindings}]})
    scope_rule = {"field": "project", "op": "not_empty" if project_work else "empty"}
    # Standalone forms intentionally omit project. Conditions only reference published inputs.
    if not project_work:
        scope_rule = {"field": "title", "op": "not_empty"}
    graph = {
        "steps": [
            {"code": "start", "title": "ثبت", "type": "start", "status_code": "todo", "assignee": {"type": "subject"}},
            {
                "code": "urgent",
                "title": "مسیر فوری",
                "type": "normal",
                "status_code": "review",
                "assignee": {"type": "record_field", "field": "__record_creator"},
            },
            {
                "code": "normal",
                "title": "مسیر عادی",
                "type": "normal",
                "status_code": "queued",
                "assignee": {"type": "record_field", "field": "__record_creator"},
            },
            {"code": "end", "title": "پایان", "type": "end", "status_code": "done", "assignee": {"type": "none"}},
        ],
        "transitions": [],
    }
    for branch, op in [("urgent", "eq"), ("normal", "ne")]:
        condition = {
            "op": "and",
            "rules": [
                {"field": "priority", "op": op, "value": "urgent"},
                scope_rule,
                {
                    "op": "or",
                    "rules": [
                        {"field": "__record_creator", "op": "in", "value": [str(org[key].pk) for key in ACTORS]},
                        {"field": "title", "op": "empty"},
                    ],
                },
            ],
        }
        graph["transitions"].extend(
            [
                {
                    "code": f"route-{branch}",
                    "from": "start",
                    "to": branch,
                    "kind": "advance",
                    "auto": True,
                    "label": branch,
                    "condition": condition,
                },
                {
                    "code": f"blocked-{branch}",
                    "from": branch,
                    "to": "end",
                    "kind": "end",
                    "label": "شرط برقرار نیست",
                    "condition": {"field": "priority", "op": "eq", "value": "low"},
                },
                {
                    "code": f"finish-{branch}",
                    "from": branch,
                    "to": "end",
                    "kind": "end",
                    "label": "پایان",
                    "condition": condition,
                },
            ]
        )
    created = admin.post(
        base + "workflows/definitions/",
        {
            "entity": "ticket",
            "subtype": subtype_code,
            "title": "ماتریس شرط",
            "graph": graph,
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    version = created.data["versions"][0]
    published = admin.post(base + f"workflows/versions/{version['id']}/publish/", {}, format="json")
    assert published.status_code == 200, published.data
    for index, key in enumerate(ACTORS):
        actor = org[key]
        client = client_for(actor)
        priority = "urgent" if index % 2 == 0 else "high"
        expected = "urgent" if priority == "urgent" else "normal"
        values = {"title": f"آزمون شرط {key}", "priority": priority}
        if project:
            values["project"] = str(project.pk)
        if index % 2 == 0:
            values["ticket_assignees"] = [str(actor.pk)]
        response = client.post(
            base + "engine/entities/ticket/records/",
            {
                "subtype": subtype_code,
                "values": values,
            },
            format="json",
        )
        assert response.status_code == 201, (key, response.data)
        instance = WorkflowInstance.objects.get(entity=root, record_id=response.data["id"])
        assert instance.current_step == expected and instance.status == "running", (key, instance.error_message)
        assert instance.step_runs.get(status="active").assignee_id == actor.pk
        before = (instance.current_step, instance.revision, instance.decisions.count())
        path = base + f"workflows/runs/{instance.pk}/transition/"
        blocked = client.post(
            path,
            {"revision": instance.revision, "transition": f"blocked-{expected}", "values": {"priority": "low"}},
            format="json",
        )
        assert blocked.status_code == 400, (key, blocked.data)
        assert "شرط" in str(blocked.data)
        instance.refresh_from_db()
        assert (instance.current_step, instance.revision, instance.decisions.count()) == before
        unauthorized = org["outsider"] if key != "outsider" else org["employee"]
        denied = client_for(unauthorized).post(
            path,
            {
                "revision": instance.revision,
                "transition": f"finish-{expected}",
            },
            format="json",
        )
        assert denied.status_code in {403, 404}, denied.data
        done = client.post(path, {"revision": instance.revision, "transition": f"finish-{expected}"}, format="json")
        assert done.status_code == 200, (key, done.data)
        instance.refresh_from_db()
        assert instance.status == "completed" and not instance.error_message
        assert EntityRecord.objects.get(entity=root, source_id=instance.record_id).data.get("priority") == priority


def test_condition_choices_follow_shared_roles_grants_revocation_and_project_scope(org):
    workspace = org["workspace"]
    base = f"/api/workspaces/{workspace.slug}/engine/condition-options/"
    visible = Project.objects.create(workspace=workspace, name="پروژه مشترک", identifier="VIS")
    hidden = Project.objects.create(workspace=workspace, name="پروژه محرمانه", identifier="HID")
    for key in ACTORS:
        ProjectMember.objects.get_or_create(
            workspace=workspace, project=visible, member=org[key], defaults={"role": 15}
        )
    assert APIClient().get(base + "project/").status_code in {401, 403}
    for key in ACTORS[1:]:
        client = client_for(org[key])
        assert client.get(base + "priority/").status_code == 403
        grant(org[key], "FormDesigner.Access", "Project.View")
        choices = client.get(base + "project/")
        assert choices.status_code == 200, (key, choices.data)
        ids = {row["id"] for row in choices.data["results"]}
        assert str(visible.pk) in ids and str(hidden.pk) not in ids, (key, choices.data)
        resolved = client.get(base + "project/", {"resolve": "true", "selected": str(hidden.pk)})
        assert resolved.status_code == 200 and not resolved.data["results"], (key, resolved.data)
        for code in ["priority", "ticket_state", "ticket_assignees"]:
            response = client.get(base + code + "/")
            assert response.status_code == 200 and response.data["results"], (key, code, response.data)
            assert all(row["title"] and row["title"] != row["id"] for row in response.data["results"])
        role = OrganizationRole.objects.get(workspace=workspace, name=f"role-{org[key].username}")
        RolePermission.objects.filter(role=role, permission__code="FormDesigner.Access").delete()
        assert client.get(base + "priority/").status_code == 403
        grant(org[key], "FormDesigner.Access")
        assert client.get(base + "priority/").status_code == 200
    admin_choices = client_for(org["admin"]).get(base + "project/")
    assert {str(visible.pk), str(hidden.pk)} <= {row["id"] for row in admin_choices.data["results"]}
    shared = OrganizationRole.objects.create(workspace=workspace, name="نقش مشترک شرط‌ها")
    permission = OrganizationPermission.objects.get(workspace=workspace, code="FormDesigner.Access")
    RolePermission.objects.create(role=shared, permission=permission)
    for key in ["employee", "colleague"]:
        RolePermission.objects.filter(role__name=f"role-{org[key].username}", permission=permission).delete()
        UserOrganizationRole.objects.create(workspace=workspace, role=shared, user=org[key])
    for field in ["project", "priority", "ticket_state", "ticket_assignees"]:
        first = client_for(org["employee"]).get(base + field + "/")
        second = client_for(org["colleague"]).get(base + field + "/")
        assert first.status_code == second.status_code == 200
        assert first.data == second.data
