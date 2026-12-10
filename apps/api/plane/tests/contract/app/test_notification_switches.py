import json

import pytest
from django.utils import timezone

from plane.app.services.crm_notifications import notify_members, issue_activity_enabled
from plane.bgtasks.issue_activities_task import issue_activity
from plane.bgtasks.notification_task import notifications
from plane.db.models import UserNotificationPreference, Notification, ProjectMember, IssueAssignee, IssueSubscriber
from .test_crm_access_control import member
from .test_organization_routing import create_issue
from .test_ticket_five import org, ticket, client_for

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("switch,field", [("property_change", "priority"), ("state_change", "state"), ("comment", "comment"), ("crm_routing", "assignees"), ("crm_ticket_status", "state"), ("issue_completed", "state")])
def test_specific_switch_cannot_be_overridden_by_property_notifications(workspace, switch, field):
    user = member(workspace, "switch-owner")
    p = UserNotificationPreference.objects.get(user=user, workspace=None, project=None)
    setattr(p, switch, False)
    assert not issue_activity_enabled(p, field, completed=switch == "issue_completed")


@pytest.mark.parametrize("switch,field", [("crm_routing", "assignees"), ("crm_ticket_status", "state"), ("property_change", "priority")])
def test_workspace_notifications_follow_saved_switch_and_reenable(session_client, workspace, switch, field):
    first, second = member(workspace, "switch-first"), member(workspace, "switch-second")
    session_client.force_authenticate(user=first)
    path = "/api/users/me/notification-preferences/"
    for enabled in (False, True, False):
        response = session_client.patch(path, {switch: enabled}, format="json")
        assert response.status_code == 200 and response.data[switch] is enabled
        before = Notification.objects.filter(receiver=first).count()
        notify_members(workspace.id, [first.id, second.id], actor_id=None, sender="crm:workspace_task", entity_name="account", title="QA", data={"issue_activity": {"field": field, "new_value": "in_progress"}})
        assert Notification.objects.filter(receiver=first).count() == before + int(enabled)
    assert Notification.objects.filter(receiver=second).count() == 3


def test_native_in_app_notifications_stop_and_restart_with_saved_preference(workspace, create_user, mocker, session_client):
    user = member(workspace, "native-switch")
    issue = create_issue(workspace)
    ProjectMember.objects.create(project=issue.project, member=user, role=15)
    IssueAssignee.objects.create(project=issue.project, issue=issue, assignee=user)
    IssueSubscriber.objects.create(workspace=workspace, project=issue.project, issue=issue, subscriber=user)
    mocker.patch("plane.bgtasks.issue_activities_task.notifications.delay", side_effect=notifications.run)
    session_client.force_authenticate(user=user)
    for index, enabled in enumerate((False, True, False)):
        result = session_client.patch("/api/users/me/notification-preferences/", {"property_change": enabled}, format="json")
        assert result.status_code == 200
        before = Notification.objects.filter(receiver=user).count()
        issue_activity.run(type="issue.activity.updated", issue_id=str(issue.id), project_id=str(issue.project_id), actor_id=str(create_user.id), epoch=int(timezone.now().timestamp()), notification=True, requested_data=json.dumps({"priority": "urgent" if index != 1 else "high"}), current_instance=json.dumps({"priority": "none"}))
        assert Notification.objects.filter(receiver=user).count() == before + int(enabled)


def test_deadline_popup_honors_the_notification_switch(org):
    from datetime import timedelta
    from plane.db.models import Issue
    user = org["employee"]
    row = ticket(org, assignee=user, target_minutes=60)
    now = timezone.now()
    Issue.objects.filter(pk=row.pk).update(status="in_progress", target_started_at=now-timedelta(hours=2), target_anchor_at=now-timedelta(hours=2), target_at=now-timedelta(hours=1), target_calendar={"mode":"elapsed"})
    client = client_for(user)
    for enabled in (False, True, False):
        saved = client.patch('/api/users/me/notification-preferences/', {"crm_deadline":enabled}, format="json")
        assert saved.status_code == 200
        response = client.get(f'/api/workspaces/{org["workspace"].slug}/ticket-deadlines/action-center/')
        assert response.status_code == 200
        assert (str(row.id) in {item["id"] for item in response.data["overdue"]}) is enabled
