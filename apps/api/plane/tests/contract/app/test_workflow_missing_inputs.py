"""Published work routes must follow each subtype's actual form inputs."""
import pytest

from plane.db.models import EntityType, FieldDefinition, Issue, IssueAssignee, WorkflowInstance
from .test_ticket_five import org, client_for
from .test_unit_manager_followup import publish

pytestmark = [pytest.mark.django_db, pytest.mark.contract]

TYPES = ["ticket-support-solved", "ticket-bug", "ticket-feature", "ticket-update", "ticket-it-service",
         "ticket-other", "ticket-phone", "ticket-administrative"]


def setup_route(org, subtype_code, bindings, *, missing=(), recipient=None, auto=False):
    workspace, admin = org["workspace"], client_for(org["admin"])
    root = EntityType.objects.get(workspace=workspace, code="ticket")
    subtype = EntityType.objects.get(workspace=workspace, code=subtype_code)
    layout = {"independent": True, "sections": [{"id": "main", "bindings": bindings}]}
    publish(admin, workspace, subtype, layout)
    steps = [
        {"code": "start", "title": "ثبت", "type": "start", "status_code": "review",
         "required_fields": list(missing), "editable_fields": list(missing),
         "assignee": {"type": "subject"}},
        {"code": "review", "title": "بررسی", "type": "normal", "status_code": "review",
         "required_fields": list(missing), "editable_fields": list(missing),
         "assignee": {"type": "record_field", "field": recipient} if recipient else {"type": "subject"}},
        {"code": "end", "title": "پایان", "type": "end", "status_code": "done"},
    ]
    graph = {"steps": steps, "transitions": [
        {"code": "submit", "from": "start", "to": "review", "kind": "advance", "label": "ارسال", "auto": auto},
        {"code": "finish", "from": "review", "to": "end", "kind": "end", "label": "پایان"},
    ]}
    base = f"/api/workspaces/{workspace.slug}/"
    response = admin.post(base + "workflows/definitions/", {
        "entity": root.code, "subtype": subtype.code, "title": "Form controlled route", "graph": graph,
    }, format="json")
    assert response.status_code == 201, response.data
    version_id = response.data["versions"][0]["id"]
    checked = admin.post(base + f"workflows/versions/{version_id}/validate/", {}, format="json")
    assert checked.status_code == 200 and checked.data["valid"], checked.data
    response = admin.post(base + f"workflows/versions/{version_id}/publish/", {}, format="json")
    assert response.status_code == 200, response.data
    return base, root, subtype, graph, version_id


@pytest.mark.parametrize("subtype_code", TYPES)
def test_all_work_types_create_edit_refer_and_complete_without_unbound_inputs(org, subtype_code):
    bindings = [{"field": "title", "source": "name", "required": True}]
    absent = ["assignee", "ticket_assignees", "project", "due_date", "priority", "rich_description", "ticket_phone_reason"]
    base, root, subtype, _, _ = setup_route(org, subtype_code, bindings, missing=absent)
    member = client_for(org["employee"])
    created = member.post(base + "engine/entities/ticket/records/", {
        "subtype": subtype.code, "values": {"title": f"Minimal {subtype.code}"},
    }, format="json")
    assert created.status_code == 201, created.data
    assert set(created.data["values"]) == {"title"}
    identifier = created.data["id"]
    assert not IssueAssignee.objects.filter(issue_id=identifier).exists()
    edited = member.patch(base + f"engine/entities/ticket/records/{identifier}/", {
        "revision": created.data["revision"], "values": {"title": f"Edited {subtype.code}"},
    }, format="json")
    assert edited.status_code == 200, edited.data
    instance = WorkflowInstance.objects.get(entity=root, record_id=identifier)
    referred = member.post(base + f"workflows/runs/{instance.pk}/reassign/", {
        "revision": instance.revision, "user": str(org["colleague"].pk), "reason": "ارجاع آزمایشی",
    }, format="json")
    # Reassignment uses workflow authority, not a removed recipient form input.
    assert referred.status_code == 403, referred.data
    referred = client_for(org["admin"]).post(base + f"workflows/runs/{instance.pk}/reassign/", {
        "revision": instance.revision, "user": str(org["colleague"].pk), "reason": "ارجاع مجاز بدون ورودی گیرنده",
    }, format="json")
    assert referred.status_code == 200, referred.data
    for transition in ("submit", "finish"):
        instance.refresh_from_db()
        actor = client_for(org["colleague"]) if transition == "submit" else member
        response = actor.post(base + f"workflows/runs/{instance.pk}/transition/", {
            "revision": instance.revision, "transition": transition,
        }, format="json")
        assert response.status_code == 200, response.data
    instance.refresh_from_db()
    assert instance.status == "completed" and not instance.error_message
    assert Issue.objects.get(pk=identifier).status == "done"


@pytest.mark.parametrize("removed_user", [False, True])
def test_removed_custom_input_does_not_block_existing_and_new_work_routes(org, removed_user):
    workspace = org["workspace"]
    field = FieldDefinition.objects.create(workspace=workspace, code="removed_custom_input", title="ورودی قابل حذف",
                                            kind="user" if removed_user else "long_text")
    bindings = [{"field": "title", "source": "name", "required": True}, {"field": field.code}]
    base, root, subtype, graph, version_id = setup_route(org, "ticket-other", bindings, missing=[field.code],
                                                       recipient=field.code if removed_user else None)
    member = client_for(org["employee"])
    before = member.post(base + "engine/entities/ticket/records/", {
        "subtype": subtype.code, "values": {"title": "Created before form removal", field.code: str(org["employee"].pk) if removed_user else "مقدار قبلی"},
    }, format="json")
    assert before.status_code == 201, before.data
    publish(client_for(org["admin"]), workspace, subtype, {"independent": True, "sections": [{"id": "main", "bindings": bindings[:1]}]})
    field.delete()
    checked = client_for(org["admin"]).post(base + f"workflows/versions/{version_id}/validate/", {"graph": graph}, format="json")
    assert checked.status_code == 200 and checked.data["valid"], checked.data
    after = member.post(base + "engine/entities/ticket/records/", {"subtype": subtype.code,
        "values": {"title": "Created after form removal"}}, format="json")
    assert after.status_code == 201, after.data
    for data in (before.data, after.data):
        instance = WorkflowInstance.objects.get(entity=root, record_id=data["id"])
        response = member.post(base + f"workflows/runs/{instance.pk}/transition/", {
            "revision": instance.revision, "transition": "submit",
        }, format="json")
        assert response.status_code == 200, response.data
        instance.refresh_from_db()
        assert instance.status == "running" and not instance.error_message
        if removed_user:
            assert instance.step_runs.get(step_code="review").assignee_id is None
        else:
            completed = member.post(base + f"workflows/runs/{instance.pk}/transition/", {
                "revision": instance.revision, "transition": "finish",
            }, format="json")
            assert completed.status_code == 200, completed.data


@pytest.mark.parametrize("visibility", ["hidden", "conditional", "inactive"])
def test_invisible_or_inactive_input_cannot_be_a_hidden_completion_requirement(org, visibility):
    workspace = org["workspace"]
    field = FieldDefinition.objects.create(workspace=workspace, code="unavailable_input", title="ورودی ناموجود در فرم کاربر", kind="long_text")
    binding = {"field": field.code}
    if visibility == "hidden":
        binding["hidden"] = True
    elif visibility == "conditional":
        binding["visible_if"] = {"field": "title", "op": "eq", "value": "Show input"}
    else:
        field.is_active = False
        field.save(update_fields=["is_active"])
    base, root, subtype, _, _ = setup_route(org, "ticket-other", [
        {"field": "title", "source": "name", "required": True}, binding,
    ], missing=[field.code])
    member = client_for(org["employee"])
    created = member.post(base + "engine/entities/ticket/records/", {"subtype": subtype.code,
        "values": {"title": "Do not show input"}}, format="json")
    assert created.status_code == 201, created.data
    instance = WorkflowInstance.objects.get(entity=root, record_id=created.data["id"])
    for transition in ("submit", "finish"):
        instance.refresh_from_db()
        response = member.post(base + f"workflows/runs/{instance.pk}/transition/", {
            "revision": instance.revision, "transition": transition,
        }, format="json")
        assert response.status_code == 200, response.data
    instance.refresh_from_db()
    assert instance.status == "completed" and not instance.error_message


def test_workflow_auto_transition_reads_the_actual_subtype_field_definition(org):
    workspace = org["workspace"]
    field = FieldDefinition.objects.create(workspace=workspace, code="subtype_counter", title="تعداد", kind="integer")
    base, root, subtype, graph, version_id = setup_route(org, "ticket-other", [
        {"field": "title", "source": "name", "required": True}, {"field": field.code},
    ])
    # Create a new draft; published graph snapshots stay immutable.
    admin = client_for(org["admin"])
    from plane.db.models import WorkflowVersion
    definition_id = WorkflowVersion.objects.get(pk=version_id).definition_id
    draft = admin.post(base + f"workflows/definitions/{definition_id}/versions/", {}, format="json")
    assert draft.status_code == 201, draft.data
    version_id = draft.data["id"]
    graph["transitions"][0].update(auto=True, condition={"field": field.code, "op": "gte", "value": "2"})
    saved = admin.put(base + f"workflows/versions/{version_id}/", {"graph": graph}, format="json")
    assert saved.status_code == 200, saved.data
    assert admin.post(base + f"workflows/versions/{version_id}/publish/", {}, format="json").status_code == 200
    member = client_for(org["employee"])
    for value, expected in ((10, "review"), (1, "start")):
        created = member.post(base + "engine/entities/ticket/records/", {"subtype": subtype.code,
            "values": {"title": f"Counter {value}", field.code: value}}, format="json")
        assert created.status_code == 201, created.data
        instance = WorkflowInstance.objects.get(entity=root, record_id=created.data["id"])
        assert instance.current_step == expected and instance.status == "running" and not instance.error_message


@pytest.mark.parametrize("operator,value", [("eq", "ok"), ("ne", "ok"), ("empty", None), ("not_empty", None)])
def test_removed_condition_input_can_be_saved_but_never_implicitly_approves_a_work_item(org, operator, value):
    workspace = org["workspace"]
    field = FieldDefinition.objects.create(workspace=workspace, code="old_approval_input", title="ورودی حذف‌شدهٔ شرط", kind="short_text")
    base, root, subtype, graph, version_id = setup_route(org, "ticket-other", [
        {"field": "title", "source": "name", "required": True}, {"field": field.code},
    ])
    admin = client_for(org["admin"])
    publish(admin, workspace, subtype, {"independent": True, "sections": [{"id": "main", "bindings": [
        {"field": "title", "source": "name", "required": True},
    ]}]})
    from plane.db.models import WorkflowVersion
    definition_id = WorkflowVersion.objects.get(pk=version_id).definition_id
    draft = admin.post(base + f"workflows/definitions/{definition_id}/versions/", {}, format="json")
    assert draft.status_code == 201, draft.data
    version_id = draft.data["id"]
    graph["transitions"][0].update(auto=True, condition={"field": field.code, "op": operator, "value": value})
    graph["transitions"].append({"code": "manual", "from": "start", "to": "review", "kind": "advance", "label": "ارسال دستی"})
    saved = admin.put(base + f"workflows/versions/{version_id}/", {"graph": graph}, format="json")
    assert saved.status_code == 200, saved.data
    checked = admin.post(base + f"workflows/versions/{version_id}/validate/", {}, format="json")
    assert checked.status_code == 200 and checked.data["valid"], checked.data
    published = admin.post(base + f"workflows/versions/{version_id}/publish/", {}, format="json")
    assert published.status_code == 200, published.data
    member = client_for(org["employee"])
    created = member.post(base + "engine/entities/ticket/records/", {
        "subtype": subtype.code, "values": {"title": "No conditional input"},
    }, format="json")
    assert created.status_code == 201, created.data
    instance = WorkflowInstance.objects.get(entity=root, record_id=created.data["id"])
    assert instance.current_step == "start" and instance.status == "running" and not instance.error_message
    # Even importing an old value cannot reactivate a condition whose input was removed.
    from plane.app.services import workflow_engine
    assert not workflow_engine.transition_available(instance, graph["transitions"][0], {field.code: "ok"})
    advanced = member.post(base + f"workflows/runs/{instance.pk}/transition/", {
        "revision": instance.revision, "transition": "manual",
    }, format="json")
    assert advanced.status_code == 200, advanced.data
