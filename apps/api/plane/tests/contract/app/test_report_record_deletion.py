"""Deletion preview, ticket timers and retained daily-report history agree."""

from datetime import timedelta

import pytest

from plane.app.services.ticket_work_sessions import reconcile, day_seconds
from plane.db.models import DailyReportItem, Issue, IssueAssignee, Project, ProjectMember, State, TicketWorkSession, WorkspaceTask
from .test_ticket_eight import D, at, client_for, frozen, get_day, org, put_day, ticket, url, ws

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("status", ["todo", "in_progress", "done"])
@pytest.mark.parametrize("projected", [False, True])
def test_preview_then_delete_native_ticket_closes_timer_without_missing_record(org, status, projected):
    user, workspace = org["employee"], ws(org)
    extra = {"status": status}
    if projected:
        project = Project.objects.create(workspace=workspace, name="پروژهٔ حذف", identifier="DEL")
        ProjectMember.objects.create(project=project, workspace=workspace, member=org["admin"], role=20)
        state = State.objects.create(
            workspace=workspace,
            project=project,
            name=status,
            group={"todo": "unstarted", "in_progress": "started", "done": "completed"}[status],
        )
        extra.update(project=project, state=state)
    with frozen(at(D, 8)):
        issue = ticket(org, user, **extra)
    session = TicketWorkSession.objects.filter(issue=issue, ends_at__isnull=True).first()
    client = client_for(org["admin"])
    path = url(org, f"engine/entities/ticket/records/{issue.id}/")
    preview = client.get(path + "delete-preview/")
    assert preview.status_code == 200 and preview.data["result"] == "delete", preview.data
    with frozen(at(D, 10)):
        deleted = client.delete(path + "?confirm_relations=true")
    assert deleted.status_code == 204, deleted.data
    removed = Issue.all_objects.get(pk=issue.pk)
    assert removed.deleted_at == at(D, 10)
    assert not Issue.objects.filter(pk=issue.pk).exists()
    assert client.get(path).status_code == 404
    assert client.get(path + "delete-preview/").status_code == 404
    assert not TicketWorkSession.objects.filter(issue=issue, ends_at__isnull=True).exists()
    if session:
        session.refresh_from_db()
        assert session.ends_at == at(D, 10)
        assert day_seconds(workspace, user, D, now=at(D, 16))[issue.pk] == 120 * 60
    with frozen(at(D + timedelta(days=1), 12)):
        reconcile(removed)
    assert not TicketWorkSession.objects.filter(issue=issue, ends_at__isnull=True).exists()
    if session:
        session.refresh_from_db()
        assert session.ends_at == at(D, 10)


def test_deleting_ticket_retains_submitted_daily_report_time_and_history(org):
    user, workspace = org["employee"], ws(org)
    with frozen(at(D, 8)):
        issue = ticket(org, user, status="in_progress")
    result = put_day(
        org,
        user,
        now=at(D, 10),
        submit=True,
        items=[
            {
                "kind": "in_progress",
                "text": "رسیدگی ثبت‌شده",
                "issue_id": str(issue.pk),
            }
        ],
    )
    assert result.status_code == 200, result.data
    saved = DailyReportItem.objects.get(report_id=result.data["report"]["id"])
    with frozen(at(D, 11)):
        deleted = client_for(org["admin"]).delete(
            url(org, f"engine/entities/ticket/records/{issue.pk}/?confirm_relations=true")
        )
    assert deleted.status_code == 204, deleted.data
    saved.refresh_from_db()
    assert saved.worked_seconds == 120 * 60
    report = get_day(org, user, now=at(D, 12))
    assert report.status_code == 200, report.data
    row = report.data["report"]["items"][0]
    assert row["worked_seconds"] == 120 * 60 and row["issue"]["hidden"]
    history = client_for(user).get(url(org, f"daily-reports/day/{D}/history/"))
    assert history.status_code == 200 and history.data["events"]


def test_legacy_task_proxy_deletion_closes_the_same_ticket_session(org):
    workspace, user = ws(org), org["employee"]
    with frozen(at(D, 8)):
        task = WorkspaceTask(workspace=workspace, name="کار قدیمی", status="in_progress")
        task.save(created_by_id=user.pk)
        IssueAssignee.objects.create(workspace=workspace, issue=task, assignee=user)
    with frozen(at(D, 9)):
        task.delete()
    assert Issue.all_objects.get(pk=task.pk).deleted_at == at(D, 9)
    session = TicketWorkSession.objects.get(issue=task)
    assert session.ends_at == at(D, 9)


def test_refused_delete_does_not_change_ticket_or_timer(org):
    user = org["employee"]
    with frozen(at(D, 8)):
        issue = ticket(org, user, status="in_progress")
    client = client_for(user)
    path = url(org, f"engine/entities/ticket/records/{issue.pk}/")
    with frozen(at(D, 10)):
        assert client.get(path + "delete-preview/").status_code == 403
        assert client.delete(path + "?confirm_relations=true").status_code == 403
    issue.refresh_from_db()
    assert issue.deleted_at is None
    assert TicketWorkSession.objects.filter(issue=issue, ends_at__isnull=True).count() == 1


def test_late_reconciliation_closes_session_at_actual_deletion_time(org):
    with frozen(at(D, 8)):
        issue = ticket(org, org["employee"], status="in_progress")
    Issue.objects.filter(pk=issue.pk).update(deleted_at=at(D, 10))
    reconcile(issue, now=at(D + timedelta(days=1), 12))
    session = TicketWorkSession.objects.get(issue=issue)
    assert session.ends_at == at(D, 10)
    assert not TicketWorkSession.objects.filter(issue=issue, ends_at__isnull=True).exists()
