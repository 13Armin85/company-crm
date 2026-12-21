"""Leave routing conditions use the requester's live organization memberships."""

from copy import deepcopy
from uuid import uuid4

import pytest
from rest_framework.exceptions import ValidationError

from plane.app.services import leave_requests as leave
from plane.app.services import workflow_engine as workflows
from plane.db.models import (
    OrganizationRole, UserOrganizationRole, WorkflowDefinition, WorkflowInstance, WorkflowVersion, Workspace, WorkspaceMember,
)
from .test_leave_requests import (
    active_template, client_for, give_signature, org, private_storage, publish_route, submitted, wf_act,
)

pytestmark = [pytest.mark.django_db, pytest.mark.contract]
FIELD = "__requester_roles"


def conditional_route(role):
    graph = leave.LeaveRequestSource().default_graph(None)
    for step in graph["steps"]:
        if step.get("assignee", {}).get("type") == "role":
            step["assignee"]["role_id"] = str(OrganizationRole.objects.get(workspace=role.workspace, name="role-manager").pk)
    manager = next(step for step in graph["steps"] if step["type"] == "approval")
    alternate = {**deepcopy(manager), "code": "alternate", "title": "مسیر جایگزین"}
    graph["steps"].insert(2, alternate)
    original = list(graph["transitions"])
    submit = next(edge for edge in original if edge["from"] == "request")
    submit["condition"] = {"field": FIELD, "op": "contains", "value": str(role.pk)}
    graph["transitions"].append({
        **submit, "code": "without_role", "to": "alternate",
        "condition": {"field": FIELD, "op": "not_contains", "value": str(role.pk)},
    })
    graph["transitions"].extend(
        {**edge, "code": "alt_" + edge["code"], "from": "alternate"}
        for edge in original if edge["from"] == manager["code"]
    )
    return graph, manager["code"]


@pytest.mark.parametrize("has_role", [True, False])
def test_real_signed_leave_uses_requester_role_and_preserves_approval_signature(org, has_role):
    workspace, requester, manager = org["workspace"], org["employee"], org["manager"]
    role = OrganizationRole.objects.create(workspace=workspace, name="شرط قابل تنظیم")
    # Giving this role to the approver must never make the requester match it.
    UserOrganizationRole.objects.create(workspace=workspace, user=manager, role=role)
    if has_role:
        UserOrganizationRole.objects.create(workspace=workspace, user=requester, role=role)
    graph, manager_step = conditional_route(role)
    active_template(org)
    give_signature(org, requester)
    give_signature(org, manager)
    publish_route(org, graph)
    data = submitted(org)
    instance = WorkflowInstance.objects.get(record_id=data["id"])
    assert instance.current_step == (manager_step if has_role else "alternate")
    approve = "approve" if has_role else "alt_approve"
    assert wf_act(manager, workspace, data["id"], approve).status_code == 400
    assert wf_act(manager, workspace, data["id"], approve, confirm_signature=True).status_code == 200


def test_metadata_and_simulation_load_real_requester_roles_and_ignore_spoofed_values(org):
    workspace, requester = org["workspace"], org["employee"]
    role = OrganizationRole.objects.get(workspace=workspace, name="role-employee")
    graph, manager_step = conditional_route(role)
    definition = WorkflowDefinition.objects.create(workspace=workspace, entity=leave.leave_entity(workspace), title="شرط نقش")
    assert workflows.validate_graph(definition, graph) == []
    for who, expected in ((requester, manager_step), (org["colleague"], "alternate")):
        # The creator and the supplied roles intentionally disagree with the subject.
        path = workflows.simulate(definition, graph, {FIELD: [str(role.pk)] if who != requester else []},
                                  subject=who, creator=requester)
        assert path[1]["step"] == expected
    with pytest.raises(ValidationError, match="subject"):
        workflows.simulate(definition, graph, {FIELD: [str(role.pk)]}, creator=requester)
    base = f"/api/workspaces/{workspace.slug}/workflows/"
    response = client_for(org["admin"]).get(base + "meta/", {"entity": definition.entity.code})
    assert response.status_code == 200
    field = next(field for field in response.data["fields"] if field["code"] == FIELD)
    assert field["kind"] == "role"
    assert field["config"] == {"multiple": True, "readonly": True, "provider": "workflow_requester_roles"}
    assert any(item["id"] == str(role.pk) for item in response.data["roles"])
    # The HTTP simulation endpoint uses the same server-derived values.
    version = WorkflowVersion.objects.create(definition=definition, number=1, graph=graph)
    simulated = client_for(org["admin"]).post(base + f"versions/{version.pk}/simulate/", {
        "graph": graph, "subject": str(org["colleague"].pk), "values": {FIELD: [str(role.pk)]},
    }, format="json")
    assert simulated.status_code == 200, simulated.data
    assert simulated.data["path"][1]["step"] == "alternate"


@pytest.mark.parametrize('matches', [True, False])
def test_named_requester_condition_simulation_uses_selected_person_not_forged_form_value(org, matches):
    workspace, requester = org['workspace'], org['employee']
    role = OrganizationRole.objects.get(workspace=workspace, name='role-employee')
    graph, manager_step = conditional_route(role)
    graph['transitions'][0]['condition'] = {'field': 'requester', 'op': 'eq', 'value': str(requester.pk)}
    alternate = next(edge for edge in graph['transitions'] if edge['code'] == 'without_role')
    alternate['condition'] = {'field': 'requester', 'op': 'ne', 'value': str(requester.pk)}
    definition = WorkflowDefinition(workspace=workspace, entity=leave.leave_entity(workspace), title='User condition')
    subject = requester if matches else org['colleague']
    values = {'requester': str(org['colleague'].pk) if matches else str(requester.pk)}
    path = workflows.simulate(definition, graph, values, subject=subject, creator=org['admin'])
    assert path[1]['step'] == (manager_step if matches else 'alternate')
    with pytest.raises(ValidationError, match='subject'):
        workflows.simulate(definition, graph, values, creator=requester)


def test_roles_are_live_multiple_and_exclude_inactive_foreign_and_deleted_assignments(org):
    workspace, requester = org["workspace"], org["employee"]
    entity = leave.leave_entity(workspace)
    first = OrganizationRole.objects.get(workspace=workspace, name="role-employee")
    baseline = set(workflows.requester_role_values(entity, {}, requester)[FIELD])
    assert str(first.pk) in baseline
    second = OrganizationRole.objects.create(workspace=workspace, name="نقش دوم")
    assignment = UserOrganizationRole.objects.create(workspace=workspace, user=requester, role=second)
    values = lambda: workflows.requester_role_values(entity, {FIELD: ["spoofed"]}, requester)[FIELD]
    assert set(values()) == baseline | {str(second.pk)}
    assignment.is_active = False
    assignment.save(update_fields=["is_active"])
    assert set(values()) == baseline
    assignment.is_active = True
    assignment.save(update_fields=["is_active"])
    second.is_active = False
    second.save(update_fields=["is_active"])
    assert set(values()) == baseline
    second.is_active = True
    second.save(update_fields=["is_active"])
    assignment.delete()
    assert set(values()) == baseline
    foreign = Workspace.objects.create(name="Other company", slug="other-role-company", owner=org["admin"])
    foreign_role = OrganizationRole.objects.create(workspace=foreign, name="نقش شرکت دیگر")
    UserOrganizationRole.objects.create(workspace=workspace, user=requester, role=foreign_role)
    assert set(values()) == baseline
    membership = WorkspaceMember.objects.get(workspace=workspace, member=requester)
    membership.is_active = False
    membership.save(update_fields=["is_active"])
    assert values() == []


@pytest.mark.parametrize("invalid", ["missing", "malformed", "inactive", "foreign", "operator"])
def test_publishing_rejects_invalid_role_conditions_including_nested_groups(org, invalid):
    workspace = org["workspace"]
    role = OrganizationRole.objects.get(workspace=workspace, name="role-employee")
    graph, _ = conditional_route(role)
    rule = graph["transitions"][0]["condition"]
    if invalid == "missing":
        rule["value"] = str(uuid4())
    elif invalid == "malformed":
        rule["value"] = [str(role.pk)]
    elif invalid == "inactive":
        role.is_active = False
        role.save(update_fields=["is_active"])
    elif invalid == "foreign":
        foreign = Workspace.objects.create(name="Foreign", slug="foreign-role", owner=org["admin"])
        rule["value"] = str(OrganizationRole.objects.create(workspace=foreign, name="Foreign role").pk)
    else:
        rule["op"] = "eq"
    graph["transitions"][0]["condition"] = {"op": "and", "rules": [rule]}
    definition = WorkflowDefinition.objects.create(workspace=workspace, entity=leave.leave_entity(workspace), title="Invalid")
    assert workflows.validate_graph(definition, graph)


def test_legacy_leave_uses_absence_subject_and_does_not_add_roles_to_other_entities(org):
    from plane.db.models import EntityType, UserAbsence
    from .test_leave_requests import NOW

    workspace, requester = org["workspace"], org["employee"]
    legacy = EntityType.objects.create(workspace=workspace, code="legacy-leave-role", title="Legacy", adapter="leave")
    absence = UserAbsence(workspace=workspace, user=requester, starts_at=NOW, ends_at=NOW, created_by=org["admin"])
    expected = set(str(pk) for pk in UserOrganizationRole.objects.filter(workspace=workspace, user=requester, is_active=True).values_list("role_id", flat=True))
    assert set(workflows.record_values(legacy, None, absence)[FIELD]) == expected
    other = EntityType.objects.create(workspace=workspace, code="not-leave-role", title="Other", adapter="")
    assert FIELD not in workflows.entity_fields(other)
    assert workflows.requester_role_values(other, {"example": 1}, requester) == {"example": 1}
