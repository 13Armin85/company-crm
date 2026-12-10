from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.app.services import ticket_core as core
from plane.db.models import Issue, Project, State
from plane.utils.work_statuses import WORK_STATUSES
from .test_ticket_five import org, ticket

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def transition(issue, code, moment):
    issue = Issue.objects.select_related("state", "workspace").get(pk=issue.pk)
    with patch("django.utils.timezone.now", return_value=moment):
        if issue.project_id:
            title, group = next((title, group) for key, title, group in WORK_STATUSES if key == code)
            issue.state, _ = State.objects.get_or_create(
                project=issue.project, name=title, defaults={"workspace": issue.workspace, "group": group}
            )
        else:
            issue.status = code
        issue.save()
    return Issue.objects.select_related("state", "workspace").get(pk=issue.pk)


@pytest.mark.parametrize("project_work", [False, True])
def test_started_clock_continues_across_every_nonterminal_status(org, project_work):
    project = Project.objects.create(workspace=org["workspace"], name="Clock", identifier="CLK") if project_work else None
    issue = ticket(org, project=project, target_minutes=180)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed"})
    start = timezone.now()
    issue = transition(issue, "in_progress", start)
    original_target, original_start = issue.target_at, issue.target_started_at
    for step, (code, _, _) in enumerate(WORK_STATUSES, start=1):
        if code in core.CLOCK_STOP_STATUSES:
            continue
        now = start + timedelta(minutes=step)
        issue = transition(issue, code, now)
        assert issue.target_started_at == original_start
        assert issue.target_anchor_at is not None
        assert issue.target_at == original_target
        assert not issue.target_calendar.get("stopped_at")
        detail = core.deadline_payload(issue, org["employee"], now=now)
        badge = core.deadline_badges([issue.id], issue.workspace, now=now)[str(issue.id)]
        assert detail["state"] in {"running", "near_due"}
        assert badge["state"] == detail["state"]
        assert badge["stopped_at"] is None
        assert detail["remaining_minutes"] == 180 - step
        assert Issue.objects.filter(pk=issue.pk).filter(core.clock_open_q()).exists()
    late = original_target + timedelta(minutes=2)
    assert core.is_overdue(issue, late)
    assert Issue.objects.filter(pk=issue.pk).filter(core.overdue_q(late)).exists()


@pytest.mark.parametrize("project_work", [False, True])
@pytest.mark.parametrize("final", sorted(core.CLOCK_STOP_STATUSES))
def test_only_final_statuses_freeze_and_reopening_resumes_without_stale_stop(org, project_work, final):
    project = Project.objects.create(workspace=org["workspace"], name="Clock", identifier="CLK") if project_work else None
    issue = ticket(org, project=project, target_minutes=180)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed"})
    start = timezone.now()
    issue = transition(issue, "in_progress", start)
    issue = transition(issue, final, start + timedelta(minutes=30))
    stopped = issue.target_calendar["stopped_at"]
    assert issue.target_anchor_at is None
    assert issue.target_anchor_minutes == 150
    assert core.deadline_payload(issue, org["employee"])["state"] == "closed"
    badge = core.deadline_badges([issue.id], issue.workspace)[str(issue.id)]
    assert badge["state"] == "closed" and badge["stopped_at"] == stopped
    assert badge["clock_target"] is not None
    # Moving among terminal statuses cannot change the frozen timestamp.
    issue = transition(issue, "closed", start + timedelta(minutes=40))
    assert issue.target_calendar["stopped_at"] == stopped
    issue = transition(issue, "review", start + timedelta(minutes=60))
    assert issue.target_started_at == start
    assert issue.target_anchor_at == start + timedelta(minutes=60)
    assert issue.target_at == start + timedelta(minutes=210)
    assert not issue.target_calendar.get("stopped_at")
    badge = core.deadline_badges([issue.id], issue.workspace, now=start + timedelta(minutes=61))[str(issue.id)]
    assert badge["stopped_at"] is None and badge["state"] != "closed"


def test_stale_stop_metadata_is_not_sent_for_a_running_table_clock(org):
    issue = ticket(org, target_minutes=180)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed"})
    now = timezone.now()
    issue = transition(issue, "in_progress", now)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed", "stopped_at": now.isoformat()})
    badge = core.deadline_badges([issue.id], issue.workspace)[str(issue.id)]
    assert badge["stopped_at"] is None
    issue = transition(issue, "in_progress", now + timedelta(minutes=1))
    # An unchanged write need not run lifecycle; a real subsequent status change reconciles it.
    issue = transition(issue, "testing", now + timedelta(minutes=2))
    assert not issue.target_calendar.get("stopped_at")


def test_reconciliation_resumes_only_existing_nonterminal_clocks_and_is_idempotent(org):
    start = timezone.now()
    issue = ticket(org, target_minutes=180)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed"})
    issue = transition(issue, "in_progress", start)
    issue = transition(issue, "done", start + timedelta(minutes=30))
    Issue.objects.filter(pk=issue.pk).update(status="review")
    terminal = ticket(org, target_minutes=180)
    Issue.objects.filter(pk=terminal.pk).update(target_calendar={"mode": "elapsed"})
    terminal = transition(terminal, "in_progress", start)
    terminal = transition(terminal, "closed", start + timedelta(minutes=30))
    original_terminal = terminal.target_calendar.copy()
    assert core.resume_nonterminal_clocks(org["workspace"], start + timedelta(minutes=60)) == 1
    issue.refresh_from_db(); terminal.refresh_from_db()
    assert issue.target_at == start + timedelta(minutes=210)
    assert not issue.target_calendar.get("stopped_at")
    assert terminal.target_calendar == original_terminal
    assert core.resume_nonterminal_clocks(org["workspace"], start + timedelta(minutes=61)) == 0


def test_elapsed_clock_without_budget_keeps_its_frozen_timestamp_in_table(org):
    issue = ticket(org)
    start = timezone.now()
    issue = transition(issue, "in_progress", start)
    issue = transition(issue, "done", start + timedelta(minutes=30))
    badge = core.deadline_badges([issue.id], issue.workspace)[str(issue.id)]
    assert badge["state"] == "closed"
    assert badge["started_at"] is not None
    assert badge["clock_target"] is None
    assert badge["stopped_at"] == issue.target_calendar["stopped_at"]
