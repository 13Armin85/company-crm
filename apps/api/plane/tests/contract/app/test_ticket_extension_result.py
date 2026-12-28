import pytest

from plane.db.models import Notification, Project, ProjectMember, WorkflowExtension, WorkspaceMember

from .test_extension_review_permissions import permit, prefix, running
from .test_ticket_five import client_for
from .test_ticket_five import org as org_fixture
from .test_workflow_engine import _work_graph, act, submitted
from .test_workflow_engine import org as workflow_org_fixture

org = org_fixture
workflow_org = workflow_org_fixture
pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("approve", [True, False])
def test_requester_opens_own_extension_result_from_inbox(org, django_capture_on_commit_callbacks, approve):
    issue = running(org)
    requester = client_for(org["employee"])
    reviewer = client_for(org["colleague"])
    permit(org, org["colleague"])
    root = prefix(org)
    request = requester.post(
        root + f"tickets/{issue.id}/extension/", {"minutes": 60, "reason": "کار ادامه دارد"}, format="json"
    )
    assert request.status_code == 201, request.data
    extension_id = request.data["id"]
    path = root + f"ticket-extensions/{extension_id}/decide/"
    assert requester.get(path).status_code == 403
    assert reviewer.get(path).data["can_decide"] is True
    reason = "توضیح تصمیم آزمایشی"
    with django_capture_on_commit_callbacks(execute=True):
        reviewed = reviewer.post(path, {"approve": approve, "reason": reason}, format="json")
    assert reviewed.status_code == 200, reviewed.data

    notice = Notification.objects.get(receiver=org["employee"], sender="crm:ticket:extension")
    inbox_detail = requester.get(root + f"users/notifications/{notice.id}/")
    assert inbox_detail.status_code == 200
    clicked_id = inbox_detail.data["data"]["crm_event"]["extension_id"]
    assert clicked_id == extension_id
    result = requester.get(root + f"ticket-extensions/{clicked_id}/decide/")
    assert result.status_code == 200, result.data
    assert result.data["can_decide"] is False
    assert result.data["extension"]["status"] == ("approved" if approve else "rejected")
    assert result.data["extension"]["decision_reason"] == reason
    assert client_for(org["outsider"]).get(path).status_code == 403
    assert requester.post(path, {"approve": True}, format="json").status_code >= 400
    WorkspaceMember.objects.filter(workspace=org["workspace"], member=org["employee"]).update(is_active=False)
    assert requester.get(path).status_code == 403


def test_requester_result_respects_project_membership(org):
    issue = running(org)
    workspace, requester = org["workspace"], org["employee"]
    project = Project.objects.create(workspace=workspace, name="Extension project", identifier="EXT")
    membership = ProjectMember.objects.create(workspace=workspace, project=project, member=requester, role=15)
    issue.project = project
    issue.save(update_fields=["project"])
    extension = WorkflowExtension.objects.create(
        issue=issue,
        scope=WorkflowExtension.Scope.TICKET,
        requested_by=requester,
        requested_target_at=issue.created_at,
        status=WorkflowExtension.Status.APPROVED,
    )
    path = prefix(org) + f"ticket-extensions/{extension.id}/decide/"
    assert client_for(requester).get(path).status_code == 200
    membership.delete()
    assert client_for(requester).get(path).status_code == 403


def test_workflow_ticket_result_notification_opens_same_read_only_view(workflow_org):
    org = workflow_org
    issue, instance = submitted(org, _work_graph())
    reviewer = org["colleague"]
    permit(org, reviewer)
    requested = act(org["employee"], instance, "extension", org["workspace"], minutes=60, reason="ادامهٔ کار")
    assert requested.status_code == 200, requested.data
    extension = WorkflowExtension.objects.get(step_run__instance=instance, status="pending")
    root = prefix(org)
    path = root + f"ticket-extensions/{extension.id}/decide/"
    response = client_for(reviewer).post(path, {"approve": True}, format="json")
    assert response.status_code == 200, response.data
    notification = Notification.objects.get(
        sender="crm:workflow",
        entity_identifier=issue.id,
        receiver=org["employee"],
        data__crm_event__extension_id=str(extension.id),
    )
    assert notification.data["crm_event"]["kind"] == "ticket_extension"
    result = client_for(org["employee"]).get(path)
    assert result.status_code == 200, result.data
    assert result.data["extension"]["status"] == "approved"
    assert result.data["can_decide"] is False
