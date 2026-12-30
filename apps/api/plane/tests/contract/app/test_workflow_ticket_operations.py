"""Native referrals/status controls follow each ticket's pinned workflow graph."""

from copy import deepcopy

import pytest
from plane.app.services import workflow_engine as engine
from plane.db.models import (
    EntityRecord,
    EntityType,
    Issue,
    IssueAssignee,
    OrganizationRole,
    Project,
    ProjectMember,
    State,
    UserOrganizationRole,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowVersion,
)
from plane.utils.work_statuses import WORK_STATUSES
from .test_ticket_five import client_for, org as org

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture(autouse=True)
def configured_web_origin(settings):
    settings.WEB_URL = "http://testserver"


def configured(
    org,
    subtype_code,
    project_work,
    *,
    manager_outside_project=False,
    initial_receiver="manager",
    implementation_rule=None,
    expected_status=201,
    legacy_support_form=False,
):
    workspace = org["workspace"]
    entity = EntityType.objects.get(workspace=workspace, code="ticket", parent__isnull=True)
    subtype = EntityType.objects.get(workspace=workspace, code=subtype_code)
    project = None
    states = {}
    if project_work:
        project = Project.objects.create(workspace=workspace, name="Configured workflow", identifier="WFT")
        for key in ("employee", "manager", "colleague", "upper", "delegate"):
            if manager_outside_project and key == "manager":
                continue
            ProjectMember.objects.create(workspace=workspace, project=project, member=org[key], role=15)
        for code, title, group in WORK_STATUSES:
            states[code] = State.objects.create(workspace=workspace, project=project, name=title, group=group)
    role = OrganizationRole.objects.create(workspace=workspace, name="Configured release owner")
    UserOrganizationRole.objects.create(workspace=workspace, user=org["upper"], role=role)
    graph = {
        "steps": [
            {
                "code": "triage",
                "title": "Triage",
                "type": "start",
                "status_code": "todo",
                "assignee": {"type": "user", "user_id": str(org[initial_receiver].pk)},
            },
            {
                "code": "implement",
                "title": "Implementation",
                "type": "normal",
                "status_code": "queued",
                "assignee": implementation_rule or {"type": "subject"},
            },
            {
                "code": "release",
                "title": "Release",
                "type": "normal",
                "status_code": "done",
                "assignee": {"type": "role", "role_id": str(role.pk)},
            },
            {
                "code": "test",
                "title": "Test",
                "type": "normal",
                "status_code": "testing",
                "assignee": {"type": "record_field", "field": "__record_creator"},
            },
            {"code": "end", "title": "Closed", "type": "end", "status_code": "closed", "assignee": {"type": "none"}},
        ],
        "transitions": [
            {"code": "handoff", "from": "triage", "to": "implement", "kind": "advance", "label": "ارجاع به برنامه‌نویس"},
            {
                "code": "complete",
                "from": "implement",
                "to": "release",
                "kind": "advance",
                "auto": True,
                "condition": {"op": "eq", "field": "ticket_state", "value": "done"},
            },
            {
                "code": "release",
                "from": "release",
                "to": "test",
                "kind": "advance",
                "auto": True,
                "condition": {"op": "eq", "field": "ticket_state", "value": "testing"},
            },
            {
                "code": "close",
                "from": "test",
                "to": "end",
                "kind": "end",
                "auto": True,
                "condition": {"op": "eq", "field": "ticket_state", "value": "closed"},
            },
        ],
    }
    definition = WorkflowDefinition.objects.create(
        workspace=workspace, entity=entity, subtype=subtype, title="Configured route"
    )
    version = WorkflowVersion.objects.create(
        definition=definition, number=1, status="published", settings_snapshot={}, graph=graph
    )
    if legacy_support_form:
        from plane.db.models import FormLayout, FormVersion

        graph["steps"][0]["assignee"] = {"type": "record_field", "field": "__record_creator"}
        version.graph = graph
        version.save(update_fields=["graph"])
        form = FormLayout.objects.get(entity=subtype)
        layout = deepcopy(FormLayout.objects.get(entity=entity).published.schema)
        layout["independent"] = True
        for binding in (item for section in layout["sections"] for item in section["bindings"]):
            if binding["field"] in {"ticket_state", "ticket_assignees"}:
                binding.pop("source", None)
        form.published = FormVersion.objects.create(layout=form, number=form.published.number + 1, schema=layout)
        form.save(update_fields=["published"])
    receiver = org["manager"] if legacy_support_form else org["employee"]
    values = {"title": "Workflow API acceptance", "ticket_assignees": [str(receiver.pk)]}
    if project:
        values["project"] = str(project.pk)
    result = client_for(org["employee"]).post(
        f"/api/workspaces/{workspace.slug}/engine/entities/ticket/records/",
        {"subtype": subtype_code, "values": values},
        format="json",
    )
    assert result.status_code == expected_status, result.data
    if expected_status != 201:
        assert not Issue.objects.filter(project=project).exists()
        assert not WorkflowInstance.objects.filter(entity=entity).exists()
        assert not EntityRecord.objects.filter(entity=entity, source_id__isnull=False).exists()
        return None
    issue = Issue.objects.get(pk=result.data["id"])
    instance = WorkflowInstance.objects.get(entity=entity, record_id=issue.pk)
    assert instance.version_id == version.pk and instance.current_step == "triage"
    return entity, issue, instance, states


def assert_owner(issue, user):
    issue.refresh_from_db()
    assert set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)) == {user.pk}


@pytest.mark.parametrize("receiver", ["manager", "outsider"])
def test_native_handoff_rejects_fixed_published_receiver_outside_project(org, receiver):
    from .test_ticket_five import grant

    grant(org[receiver], "Workflow.View")
    entity, issue, instance, states = configured(
        org,
        "ticket-bug",
        True,
        manager_outside_project=True,
        initial_receiver="employee",
        implementation_rule={"type": "user", "user_id": str(org[receiver].pk)},
    )
    options = client_for(org["employee"]).get(f"/api/workspaces/{org['workspace'].slug}/tickets/{issue.pk}/core/")
    assert str(org[receiver].pk) not in options.data["referral_targets"]
    response = client_for(org["employee"]).post(
        f"/api/workspaces/{org['workspace'].slug}/tickets/{issue.pk}/refer/",
        {"user_id": str(org[receiver].pk)},
        format="json",
    )
    assert response.status_code == 400, response.data
    assert_owner(issue, org["employee"])
    instance.refresh_from_db()
    assert instance.current_step == "triage"
    assert not ProjectMember.objects.filter(project=issue.project, member=org[receiver]).exists()


def test_dynamic_native_handoff_cannot_assign_arbitrary_person_outside_project(org):
    entity, issue, instance, states = configured(org, "ticket-bug", True, initial_receiver="employee")
    response = client_for(org["employee"]).post(
        f"/api/workspaces/{org['workspace'].slug}/tickets/{issue.pk}/refer/",
        {"user_id": str(org["outsider"].pk)},
        format="json",
    )
    assert response.status_code == 400
    assert_owner(issue, org["employee"])
    instance.refresh_from_db()
    assert instance.current_step == "triage"


@pytest.mark.parametrize("subtype", ["ticket-feature", "ticket-bug"])
def test_finance_workflow_rejects_nonmember_manager_before_creating_any_ticket(org, subtype):
    configured(org, subtype, True, manager_outside_project=True, expected_status=400)


def test_published_workflow_receiver_outside_project_cannot_create_inaccessible_ticket(org):
    configured(org, "ticket-bug", True, initial_receiver="outsider", expected_status=400)


@pytest.mark.parametrize("subtype", ["ticket-feature", "ticket-bug"])
@pytest.mark.parametrize("project_work", [True, False])
@pytest.mark.parametrize("transport", ["engine", "native"])
def test_referral_then_status_driven_workflow_completes(org, subtype, project_work, transport):
    entity, issue, instance, states = configured(org, subtype, project_work)
    assert_owner(issue, org["manager"])
    prefix = f"/api/workspaces/{org['workspace'].slug}/"
    referral = client_for(org["manager"]).post(
        prefix + f"tickets/{issue.pk}/refer/", {"user_id": str(org["colleague"].pk)}, format="json"
    )
    assert referral.status_code == 201, referral.data
    instance.refresh_from_db()
    assert instance.current_step == "implement"
    assert_owner(issue, org["colleague"])
    assert engine.record_values(entity, EntityRecord.objects.get(source_id=issue.pk), issue)["ticket_state"] == "queued"
    for actor, status, step, owner in [
        (org["colleague"], "in_progress", "implement", org["colleague"]),
        (org["colleague"], "done", "release", org["upper"]),
        (org["upper"], "testing", "test", org["employee"]),
        (org["employee"], "closed", "end", org["employee"]),
    ]:
        value = str(states[status].pk) if states else status
        if transport == "engine":
            sidecar = EntityRecord.objects.get(entity=entity, source_id=issue.pk)
            response = client_for(actor).patch(
                prefix + f"engine/entities/ticket/records/{issue.pk}/",
                {"revision": sidecar.revision, "values": {"ticket_state": value}},
                format="json",
            )
        else:
            path = f"projects/{issue.project_id}/issues/{issue.pk}/" if issue.project_id else f"tasks/{issue.pk}/"
            response = client_for(actor).patch(
                prefix + path, {"state_id" if states else "status": value}, format="json"
            )
        assert response.status_code in {200, 204}, response.data
        instance.refresh_from_db()
        assert instance.current_step == step
        assert_owner(issue, owner)
    assert instance.status == "completed"


def test_plain_referral_does_not_ignore_workflow_conditions_or_fixed_receivers(org):
    entity, issue, instance, _ = configured(org, "ticket-feature", False)
    version = instance.version
    graph = deepcopy(version.graph)
    graph["steps"][1]["assignee"] = {"type": "user", "user_id": str(org["upper"].pk)}
    version.graph = graph
    version.save()
    result = client_for(org["manager"]).post(
        f"/api/workspaces/{org['workspace'].slug}/tickets/{issue.pk}/refer/",
        {"user_id": str(org["colleague"].pk)},
        format="json",
    )
    assert result.status_code == 400
    instance.refresh_from_db()
    assert instance.current_step == "triage"
    assert_owner(issue, org["manager"])


def test_manual_status_keeps_stage_and_normal_role_handoff_still_runs(org):
    entity, issue, instance, _ = configured(org, "ticket-feature", False)
    prefix = f"/api/workspaces/{org['workspace'].slug}/"
    client_for(org["manager"]).post(
        prefix + f"tickets/{issue.pk}/refer/", {"user_id": str(org["colleague"].pk)}, format="json"
    )
    sidecar = EntityRecord.objects.get(source_id=issue.pk)
    changed = client_for(org["colleague"]).patch(
        prefix + f"engine/entities/ticket/records/{issue.pk}/",
        {"revision": sidecar.revision, "values": {"ticket_state": "closed"}},
        format="json",
    )
    assert changed.status_code == 200, changed.data
    issue.refresh_from_db()
    assert issue.status == "closed"
    instance.refresh_from_db()
    assert instance.current_step == "implement"
    role = OrganizationRole.objects.get(name="Configured release owner")
    UserOrganizationRole.objects.create(workspace=org["workspace"], user=org["delegate"], role=role)
    sidecar.refresh_from_db()
    completed = client_for(org["colleague"]).patch(
        prefix + f"engine/entities/ticket/records/{issue.pk}/",
        {"revision": sidecar.revision, "values": {"ticket_state": "done"}},
        format="json",
    )
    assert completed.status_code == 200, completed.data
    instance.refresh_from_db()
    assert instance.current_step == "release"
    assert set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)) == {
        org["upper"].pk,
        org["delegate"].pk,
    }


def test_explicit_correction_stages_can_handoff_back_to_a_visited_stage(org):
    entity, issue, instance, _ = configured(org, "ticket-feature", False)
    graph = deepcopy(instance.version.graph)
    graph["steps"].extend(
        [
            {
                "code": "correction_review",
                "title": "Correction review",
                "type": "normal",
                "status_code": "test_failed",
                "assignee": {"type": "user", "user_id": str(org["manager"].pk)},
            },
            {
                "code": "correct",
                "title": "Correction",
                "type": "normal",
                "status_code": "test_failed",
                "assignee": {"type": "subject"},
            },
        ]
    )
    graph["transitions"].extend(
        [
            {
                "code": "failed",
                "from": "test",
                "to": "correction_review",
                "kind": "return",
                "condition": {"op": "eq", "field": "ticket_state", "value": "test_failed"},
            },
            {"code": "correct", "from": "correction_review", "to": "correct", "kind": "return"},
            {
                "code": "corrected",
                "from": "correct",
                "to": "release",
                "kind": "advance",
                "auto": True,
                "condition": {"op": "eq", "field": "ticket_state", "value": "done"},
            },
        ]
    )
    instance.version.graph = graph
    instance.version.save()
    prefix = f"/api/workspaces/{org['workspace'].slug}/"

    def refer(actor, target):
        result = client_for(actor).post(
            prefix + f"tickets/{issue.pk}/refer/",
            {"user_id": str(target.pk), "reason": "Configured correction route"},
            format="json",
        )
        assert result.status_code == 201, result.data
        instance.refresh_from_db()

    def status(actor, value):
        sidecar = EntityRecord.objects.get(source_id=issue.pk)
        result = client_for(actor).patch(
            prefix + f"engine/entities/ticket/records/{issue.pk}/",
            {"revision": sidecar.revision, "values": {"ticket_state": value}},
            format="json",
        )
        assert result.status_code == 200, result.data
        instance.refresh_from_db()

    refer(org["manager"], org["colleague"])
    status(org["colleague"], "done")
    status(org["upper"], "testing")
    status(org["employee"], "test_failed")
    assert instance.current_step == "test"
    refer(org["employee"], org["manager"])
    assert instance.current_step == "correction_review"
    refer(org["manager"], org["delegate"])
    assert instance.current_step == "correct"
    assert_owner(issue, org["delegate"])
    status(org["delegate"], "done")
    assert instance.current_step == "release"
    assert_owner(issue, org["upper"])


def test_legacy_support_form_recipient_referral_and_status_share_native_values(org):
    from plane.app.services import ticket_core

    creator_rule = {"type": "record_field", "field": "__record_creator"}
    entity, issue, instance, states = configured(
        org, "ticket-support-solved", True, implementation_rule=creator_rule, legacy_support_form=True
    )
    assert_owner(issue, org["manager"])
    assert instance.step_runs.get().assignee_id == org["manager"].id
    prefix = f"/api/workspaces/{org['workspace'].slug}/"
    record = EntityRecord.objects.get(entity=entity, source_id=issue.id)
    record.data = {**record.data, "ticket_state": str(states["todo"].pk), "ticket_assignees": []}
    record.save(update_fields=["data"])
    ProjectMember.objects.create(workspace=org["workspace"], project=issue.project, member=org["admin"], role=20)
    client = client_for(org["admin"])
    rejected = client.post(
        prefix + f"tickets/{issue.pk}/refer/",
        {"user_id": str(org["outsider"].pk), "workflow_transition": "handoff"}, format="json",
    )
    assert rejected.status_code == 400, rejected.data
    referred = client.post(
        prefix + f"tickets/{issue.pk}/refer/",
        {"user_id": str(org["colleague"].pk), "workflow_transition": "handoff"}, format="json",
    )
    assert referred.status_code == 201, referred.data
    assert_owner(issue, org["colleague"])
    assert ticket_core.status_payload(issue, org["admin"])["can_change"]
    endpoint = prefix + f"engine/entities/ticket/records/{issue.pk}/"
    summary = client.get(endpoint + "summary/")
    assert summary.status_code == 200, summary.data
    fields = {field["field"]: field["value"] for field in summary.data["fields"]}
    assert fields["ticket_assignees"] == [str(org["colleague"].pk)]
    assert fields["ticket_state"] == str(states["queued"].pk)
    detail = client.get(endpoint)
    changed = client.patch(
        endpoint, {"revision": detail.data["revision"], "values": {"ticket_state": str(states["in_progress"].pk)}},
        format="json",
    )
    assert changed.status_code == 200, changed.data
    issue.refresh_from_db()
    assert issue.state_id == states["in_progress"].pk
    assert_owner(issue, org["colleague"])


def test_support_creation_without_configured_recipient_assigns_the_creator(org):
    user, workspace = org["employee"], org["workspace"]
    response = client_for(user).post(
        f"/api/workspaces/{workspace.slug}/engine/entities/ticket/records/",
        {"subtype": "ticket-support-solved", "values": {"title": "Support with an omitted recipient"}},
        format="json",
    )
    assert response.status_code == 201, response.data
    assert_owner(Issue.objects.get(pk=response.data["id"]), user)
