from django.utils import timezone
import pytest

from plane.app.services import ticket_core as core
from plane.app.services.task_visibility import visible_issues
from datetime import date
from plane.db.models import Issue, IssueAssignee, Notification, Project, ProjectMember, State
from .test_ticket_five import org, ticket, client_for, grant, started, at

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture
def project_work(org):
    project = Project.objects.create(workspace=org["workspace"], name="Shared project", identifier="PRIVATE")
    for who in ("employee", "colleague"):
        ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org[who], role=15)
    state = State.objects.create(workspace=org["workspace"], project=project, name="Todo", group="unstarted")
    mine = ticket(org, org["employee"], project=project, state=state, name="my-assigned-ticket")
    secret = ticket(org, org["colleague"], project=project, state=state, name="private-colleague-ticket")
    return project, state, mine, secret


def test_project_membership_does_not_grant_other_members_ticket_visibility(org, project_work):
    project, state, mine, secret = project_work
    client = client_for(org["employee"])
    base = f'/api/workspaces/{org["workspace"].slug}/'
    response = client.get(base + f"projects/{project.id}/issues/")
    assert response.status_code == 200, response.data
    assert str(mine.id) in str(response.data)
    assert str(secret.id) not in str(response.data)
    assert secret.name not in str(response.data)
    assert not visible_issues(Issue.objects.filter(id=secret.id), org["employee"], org["workspace"].slug).exists()


def test_direct_details_comments_history_and_identifier_cannot_bypass_scope(org, project_work):
    project, state, mine, secret = project_work
    client = client_for(org["employee"])
    base = f'/api/workspaces/{org["workspace"].slug}/'
    for path in (
        f"projects/{project.id}/issues/{secret.id}/",
        f"projects/{project.id}/issues/{secret.id}/comments/",
        f"tickets/{secret.id}/core/",
        f"tickets/{secret.id}/history/",
        f"engine/entities/ticket/records/{secret.id}/",
        f"work-items/{project.identifier}-{secret.sequence_id}/",
    ):
        response = client.get(base + path)
        assert response.status_code in {403, 404}, (path, response.status_code, response.data)
        assert secret.name not in str(response.data)
    assert client.get(base + f"tickets/{mine.id}/core/").status_code == 200


def test_ordinary_all_view_is_limited_to_personal_rows_and_navigation_has_no_all_work(org, project_work):
    project, state, mine, secret = project_work
    client = client_for(org["employee"])
    base = f'/api/workspaces/{org["workspace"].slug}/'
    for params in ({"view": "all"}, {"view": "mine"}, {"view": "all", "tab": "history"}):
        response = client.get(base + "tasks/table/", params)
        assert response.status_code == 200, response.data
        assert str(mine.id) in str(response.data["results"])
        assert str(secret.id) not in str(response.data)
    searched = client.get(base + "tasks/table/", {"view": "all", "q": secret.name})
    assert searched.status_code == 200 and searched.data["count"] == 0
    navigation = client.get(base + "navigation/")
    assert navigation.status_code == 200
    paths = {item["path"] for category in navigation.data["categories"] for item in category["items"]}
    assert "/issues" not in paths and "/my-work" in paths
    assert all(item["path"] != "/issues" for item in navigation.data["entities"])


def test_explicit_view_all_grant_enables_wider_scope_and_navigation(org, project_work):
    project, state, mine, secret = project_work
    grant(org["employee"], "Issue.ViewAll")
    client = client_for(org["employee"])
    base = f'/api/workspaces/{org["workspace"].slug}/'
    result = client.get(base + "tasks/table/", {"view": "all"})
    assert result.status_code == 200, result.data
    assert str(secret.id) in str(result.data["results"])
    assert client.get(base + f"tickets/{secret.id}/core/").status_code == 200
    nav = client.get(base + "navigation/")
    assert all(item["path"] != "/issues" for category in nav.data["categories"] for item in category["items"])
    admin_nav = client_for(org["admin"]).get(base + "navigation/")
    assert any(item["path"] == "/issues" for category in admin_nav.data["categories"] for item in category["items"])


def test_my_complete_history_keeps_done_archived_and_referred_work(org, project_work):
    project, state, mine, secret = project_work
    completed = State.objects.create(workspace=org["workspace"], project=project, name="Done", group="completed")
    done = ticket(org, org["employee"], project=project, state=completed, name="my-completed-ticket")
    archived = ticket(org, org["employee"], project=project, state=state, archived_at=timezone.now(), name="my-archived-ticket")
    forwarded = ticket(org, org["employee"], project=project, state=state, name="my-forwarded-ticket")
    core.refer(org["workspace"], org["employee"], forwarded.id, {"user_id": str(org["colleague"].id)})
    client = client_for(org["employee"])
    base = f'/api/workspaces/{org["workspace"].slug}/tasks/table/'
    history = client.get(base, {"view": "mine", "tab": "history"})
    assert history.status_code == 200, history.data
    assert history.data["count"] == 4
    for issue in (mine, done, archived, forwarded):
        assert str(issue.id) in str(history.data["results"])
    assert str(secret.id) not in str(history.data)
    result = client.get(base, {"view": "mine", "tab": "done"})
    assert result.status_code == 200 and str(done.id) in str(result.data["results"])


def test_other_user_work_stream_endpoints_require_view_all(org):
    client = client_for(org["employee"])
    for suffix in ("user-issues", "user-activity", "user-stats"):
        result = client.get(f'/api/workspaces/{org["workspace"].slug}/{suffix}/{org["colleague"].id}/')
        assert result.status_code in {403, 404}, (suffix, result.status_code, result.data)
    export = client.post(f'/api/workspaces/{org["workspace"].slug}/user-activity/{org["colleague"].id}/export/', {"date": "2026-12-01"}, format="json")
    assert export.status_code in {403, 404}


def test_unauthorized_manager_receives_no_private_ticket_notification(org):
    issue = started(org, at(date(2026, 11, 14), 10))
    core.mark_overdue(now=at(date(2026, 11, 16), 12))
    assert Notification.objects.filter(receiver=org["employee"], entity_identifier=issue.id).exists()
    assert not Notification.objects.filter(receiver=org["manager"], entity_identifier=issue.id).exists()
