"""Access, transactional fan-out and exact per-user note acknowledgements."""
from uuid import uuid4
import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from plane.app.services.task_notes import unread_issue_ids
from plane.app.services.task_visibility import visible_issues
from plane.db.models import Issue, IssueComment, IssueCommentRead, Notification, Project, ProjectMember, TicketRoutingDecision, UserNotificationPreference, WorkspaceMember
from .test_ticket_five import org, ticket, grant, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_receipt_migration_matches_model():
    from django.db.migrations.loader import MigrationLoader
    from django.db.migrations.state import ModelState
    from django.test import override_settings
    # The fast contract suite uses --nomigrations; inspect the real graph here.
    with override_settings(MIGRATION_MODULES={}):
        expected = MigrationLoader(connection).project_state().models[("db", "issuecommentread")]
    actual = ModelState.from_model(IssueCommentRead)
    assert expected == actual, {"migration": expected.__dict__, "model": actual.__dict__}


def path(org, issue=None, suffix=""):
    base = f'/api/workspaces/{org["workspace"].slug}/tasks/'
    return base + (f"{issue.id}/notes/{suffix}" if issue else "note-status/")


def note(org, issue, actor="colleague", access="INTERNAL"):
    return IssueComment.objects.create(workspace=org["workspace"], project=issue.project, issue=issue, actor=org[actor], access=access, comment_html="<p>private note body</p>")


def test_internal_note_notifies_participants_without_copying_body(org, django_capture_on_commit_callbacks):
    issue = ticket(org, assignee=org["employee"])
    grant(org["outsider"], "Issue.ViewUnprojected")
    TicketRoutingDecision.objects.create(
        issue=issue, outcome="referred", referred_by=org["manager"], assigned_user=org["employee"],
    )
    assert visible_issues(Issue.objects.filter(pk=issue.pk), org["outsider"], org["workspace"].slug).exists()
    with django_capture_on_commit_callbacks(execute=True):
        created = note(org, issue)
    rows = Notification.objects.filter(sender="crm:ticket:comment", entity_identifier=issue.id)
    assert set(rows.values_list("receiver_id", flat=True)) == {org["employee"].id, org["manager"].id}
    assert all(not row.message_stripped and "private note body" not in str(row.data) for row in rows)
    assert all(row.data["comment_id"] == str(created.id) and row.data["crm_event"]["path"].endswith("?tab=notes") for row in rows)


def test_project_nonmembers_even_admin_and_inactive_members_never_receive_note(org, django_capture_on_commit_callbacks):
    project = Project.objects.create(workspace=org["workspace"], name="Private", identifier="NOTE")
    for who in ("employee", "colleague"):
        ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org[who], role=15)
    WorkspaceMember.objects.filter(workspace=org["workspace"], member=org["employee"]).update(is_active=False)
    issue = ticket(org, project=project, assignee=org["employee"])
    with django_capture_on_commit_callbacks(execute=True):
        note(org, issue)
    assert not Notification.objects.filter(sender="crm:ticket:comment").exists()
    assert client_for(org["admin"]).post(path(org, issue, "read/"), {"ids": [str(uuid4())]}, format="json").status_code == 404


@pytest.mark.parametrize("entity_name", ["issue", "workspace_task", "workflow"])
def test_historical_ticket_alert_for_unrelated_viewer_is_hidden(org, entity_name):
    viewer, workspace = org["outsider"], org["workspace"]
    grant(viewer, "Issue.ViewUnprojected")
    issue = ticket(org, org["employee"])
    Notification.objects.create(
        workspace=workspace, receiver=viewer, entity_name=entity_name, entity_identifier=issue.id,
        sender="crm:ticket:comment", title="Historical alert",
    )
    response = client_for(viewer).get(
        f"/api/workspaces/{workspace.slug}/users/notifications/",
        {"all_notifications": "true", "summary": "unread"},
    )
    assert response.status_code == 200 and response.data["unread"] == 0


def test_opt_out_does_not_remove_unread_indicator_and_bell_read_is_independent(org, django_capture_on_commit_callbacks):
    issue = ticket(org, assignee=org["employee"])
    UserNotificationPreference.objects.create(user=org["employee"], comment=False)
    with django_capture_on_commit_callbacks(execute=True):
        note(org, issue)
    assert not Notification.objects.filter(receiver=org["employee"], sender="crm:ticket:comment").exists()
    Notification.objects.update(read_at=timezone.now())
    assert issue.id in unread_issue_ids([issue.id], org["employee"])
    assert issue.id not in unread_issue_ids([issue.id], org["colleague"])


def test_receipts_are_per_user_only_exact_displayed_notes_are_acknowledged(org):
    issue = ticket(org, assignee=org["employee"])
    first = note(org, issue)
    second = note(org, issue)
    client = client_for(org["employee"])
    # Fetching a conversation or table never marks anything as seen.
    assert client.get(path(org, issue)).status_code == 200
    assert not IssueCommentRead.objects.exists()
    for selected, unread in (([first.id], True), ([first.id, second.id], False), ([second.id], False)):
        result = client.post(path(org, issue, "read/"), {"ids": [str(value) for value in selected]}, format="json")
        assert result.status_code == 200, result.data
        assert result.data["has_unread_notes"] is unread
    assert IssueCommentRead.objects.filter(user=org["employee"]).count() == 2
    assert issue.id in unread_issue_ids([issue.id], org["manager"])
    third = note(org, issue)
    client.post(path(org, issue, "read/"), {"ids": [str(second.id)]}, format="json")
    assert not IssueCommentRead.objects.filter(comment=third).exists()
    assert issue.id in unread_issue_ids([issue.id], org["employee"])


@pytest.mark.parametrize("ids", [[], ["bad-id"], None, "not-a-list", [str(uuid4())] * 101])
def test_read_validates_bounded_ids(org, ids):
    issue = ticket(org, assignee=org["employee"])
    result = client_for(org["employee"]).post(path(org, issue, "read/"), {"ids": ids}, format="json")
    assert result.status_code == 400
    assert not IssueCommentRead.objects.exists()


def test_cross_ticket_external_and_hidden_notes_cannot_be_acknowledged_or_disclosed(org):
    mine = ticket(org, assignee=org["employee"])
    hidden = ticket(org, assignee=org["outsider"], creator=org["outsider"])
    external, secret = note(org, mine, access="EXTERNAL"), note(org, hidden, actor="outsider")
    client = client_for(org["employee"])
    response = client.post(path(org, mine, "read/"), {"ids": [str(external.id), str(secret.id)]}, format="json")
    assert response.status_code == 200 and not response.data["has_unread_notes"]
    assert not IssueCommentRead.objects.exists()
    assert client.post(path(org, hidden, "read/"), {"ids": [str(secret.id)]}, format="json").status_code == 404
    status = client.get(path(org), {"ids": f"{mine.id},{hidden.id}"})
    assert status.status_code == 200 and status.data["results"] == {str(mine.id): False}


def test_unread_lookup_is_one_query_for_a_page_and_projects_same_state_in_both_tables(org):
    issues = [ticket(org, assignee=org["employee"]) for _ in range(8)]
    for issue in issues:
        note(org, issue)
    with CaptureQueriesContext(connection) as queries:
        assert unread_issue_ids([issue.id for issue in issues], org["employee"]) == {issue.id for issue in issues}
    assert len(queries) == 1
    for view in ("all", "mine"):
        result = client_for(org["employee"]).get(f'/api/workspaces/{org["workspace"].slug}/tasks/table/', {"view": view, "tab": "all", "include_counts": "false"})
        assert result.status_code == 200, result.data
        assert len(result.data["results"]) == 8
        assert all(row["item"]["has_unread_notes"] for row in result.data["results"])


def test_rollback_never_emits_a_note_notification(org, django_capture_on_commit_callbacks):
    issue = ticket(org, assignee=org["employee"])
    with django_capture_on_commit_callbacks(execute=True):
        with transaction.atomic():
            note(org, issue)
            transaction.set_rollback(True)
    assert not Notification.objects.filter(sender="crm:ticket:comment").exists()
