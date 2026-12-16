"""Keep many differently owned work items live while exercising published routes."""

import json
from copy import deepcopy

import pytest

from plane.app.services import workflow_engine as engine
from plane.db.models import EntityRecord, EntityType, IssueAssignee, UserOrganizationRole, WorkflowInstance, WorkflowVersion
from .test_ticket_five import client_for, org as org
from .test_unit_manager_followup import publish
from .test_workflow_ticket_operations import configured, assert_owner

pytestmark = [pytest.mark.django_db, pytest.mark.contract]

WORK_TYPES = ["ticket-support-solved", "ticket-bug", "ticket-feature", "ticket-update", "ticket-it-service",
              "ticket-other", "ticket-phone", "ticket-administrative"]
BATCH_SIZE = 8


@pytest.fixture(autouse=True)
def configured_web_origin(settings):
    settings.WEB_URL = "http://testserver"


@pytest.mark.parametrize("subtype_code", WORK_TYPES)
@pytest.mark.parametrize("project_work", [False, True])
@pytest.mark.parametrize("recipient_input", [False, True])
def test_many_workflows_keep_their_own_recipients_statuses_versions_and_history(org, subtype_code, project_work, recipient_input):
    workspace = org["workspace"]
    admin = client_for(org["admin"])
    subtype = EntityType.objects.get(workspace=workspace, code=subtype_code)
    bindings = [
        {"field": "title", "source": "name"},
        {"field": "ticket_state", "source": "work_status"},
        {"field": "ticket_assignees", "source": "assignee_ids"},
    ]
    if project_work:
        bindings.append({"field": "project", "source": "project_id"})
    layout = {"independent": True, "sections": [{"id": "main", "bindings": bindings}]}
    publish(admin, workspace, subtype, layout)
    entity, seed, initial, states = configured(org, subtype_code, project_work)
    old_version = initial.version_id
    if not recipient_input:
        removed = deepcopy(layout)
        removed["sections"][0]["bindings"] = [item for item in bindings if item["field"] != "ticket_assignees"]
        publish(admin, workspace, subtype, removed)
    graph = deepcopy(initial.version.graph)
    graph["steps"].extend([
        {"code": "correction_review", "type": "normal", "title": "Review failed test", "status_code": "test_failed",
         "assignee": {"type": "user", "user_id": str(org["manager"].pk)}},
        {"code": "correct", "type": "normal", "title": "Correct implementation", "status_code": "test_failed",
         "assignee": {"type": "subject"}},
    ])
    graph["transitions"].extend([
        {"code": "failed", "from": "test", "to": "correction_review", "kind": "return", "label": "Return failed test",
         "condition": {"op": "eq", "field": "ticket_state", "value": "test_failed"}},
        {"code": "correct", "from": "correction_review", "to": "correct", "kind": "return", "label": "Correct"},
        {"code": "corrected", "from": "correct", "to": "release", "kind": "advance", "auto": True,
         "condition": {"op": "eq", "field": "ticket_state", "value": "done"}},
    ])
    version = WorkflowVersion.objects.create(definition=initial.definition, number=2, graph=graph)
    prefix = f"/api/workspaces/{workspace.slug}/"
    published = admin.post(prefix + f"workflows/versions/{version.pk}/publish/", {}, format="json")
    assert published.status_code == 200, published.data
    release_role = graph["steps"][2]["assignee"]["role_id"]
    release_users = {org["upper"].pk}
    if recipient_input:
        UserOrganizationRole.objects.create(workspace=workspace, role_id=release_role, user=org["delegate"])
        release_users.add(org["delegate"].pk)
    clients = {key: client_for(org[key]) for key in ["employee", "delegate", "manager", "colleague", "upper", "outsider"]}
    records = [(seed, initial, "employee")]
    for index in range(1, BATCH_SIZE):
        creator = "employee" if index % 2 == 0 else "delegate"
        values = {"title": f"Batch {subtype_code} {index}"}
        if project_work:
            values["project"] = str(seed.project_id)
        if recipient_input:
            values["ticket_assignees"] = [str(org[creator].pk)]
        response = clients[creator].post(prefix + "engine/entities/ticket/records/",
            {"subtype": subtype_code, "values": values}, format="json")
        assert response.status_code == 201, response.data
        from plane.db.models import Issue
        issue = Issue.objects.get(pk=response.data["id"])
        instance = WorkflowInstance.objects.get(entity=entity, record_id=issue.pk)
        assert instance.version_id == version.pk
        records.append((issue, instance, creator))
    assert WorkflowInstance.objects.filter(definition=initial.definition, status="running").count() == BATCH_SIZE
    initial.refresh_from_db()
    assert initial.version_id == old_version
    operations = 0
    for index, (issue, instance, creator) in enumerate(records):
        developer = "colleague" if index % 2 == 0 else "delegate"

        def refer(actor, target, step):
            nonlocal operations
            response = clients[actor].post(prefix + f"tickets/{issue.pk}/refer/",
                {"user_id": str(org[target].pk), "reason": "Batch handoff with independent history"}, format="json")
            assert response.status_code == 201, response.data
            operations += 1
            instance.refresh_from_db()
            assert instance.current_step == step
            assert_owner(issue, org[target])

        def status(actor, code, step):
            nonlocal operations
            value = str(states[code].pk) if states else code
            if index % 2 == 0:
                sidecar = EntityRecord.objects.get(entity=entity, source_id=issue.pk)
                response = clients[actor].patch(prefix + f"engine/entities/ticket/records/{issue.pk}/",
                    {"revision": sidecar.revision, "values": {"ticket_state": value}}, format="json")
            else:
                path = f"projects/{issue.project_id}/issues/{issue.pk}/" if project_work else f"tasks/{issue.pk}/"
                response = clients[actor].patch(prefix + path, {"state_id" if states else "status": value}, format="json")
            assert response.status_code in {200, 204}, response.data
            operations += 1
            instance.refresh_from_db()
            assert instance.current_step == step

        refer("manager", developer, "implement")
        stale = clients[developer].post(prefix + f"workflows/runs/{instance.pk}/transition/",
            {"revision": instance.revision - 1, "transition": "handoff"}, format="json")
        assert stale.status_code == 409, stale.data
        if index % 4 == 0:
            denied = clients["outsider"].post(prefix + f"workflows/runs/{instance.pk}/transition/",
                {"revision": instance.revision, "transition": "handoff"}, format="json")
            assert denied.status_code in {403, 404}, denied.data
        status(developer, "in_progress", "implement")
        status(developer, "done", "release")
        assert set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)) == release_users
        status("upper", "testing", "test")
        assert_owner(issue, org[creator])
        if index % 2:
            status(creator, "test_failed", "test")
            refer(creator, "manager", "correction_review")
            refer("manager", developer, "correct")
            status(developer, "done", "release")
            status("upper", "testing", "test")
        status(creator, "closed", "end")
        assert instance.status == "completed" and not instance.error_message
        assert instance.step_runs.filter(step_code="end").count() == 1
        assert not instance.step_runs.filter(status="active").exists()
        for _, pending, _ in records[index + 1:]:
            pending.refresh_from_db()
            assert pending.current_step == "triage" and pending.status == "running"
    print("BATCH_SCENARIO_PASSED", json.dumps({"subtype": subtype_code, "project": project_work,
        "recipient_input": recipient_input, "instances": BATCH_SIZE, "successful_mutations": operations,
        "correction_loops": BATCH_SIZE // 2, "stale_rejections": BATCH_SIZE,
        "completed": WorkflowInstance.objects.filter(definition=initial.definition, status="completed").count()}))
