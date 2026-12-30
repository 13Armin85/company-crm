from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from plane.app.services import ticket_core as core
from plane.db.models import Issue, Project, State, SurfaceConfiguration
from plane.utils.work_statuses import WORK_STATUSES
from .test_ticket_five import org, ticket, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture(autouse=True)
def elapsed_calendar(org):
    # These cases exercise elapsed budgets before the shared work calendar activates.
    SurfaceConfiguration.objects.update_or_create(
        workspace=org["workspace"], code="work-calendar",
        defaults={"definition": {"shared_from": (timezone.localdate() + timedelta(days=30)).isoformat()}},
    )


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
@pytest.mark.parametrize("code", [code for code, _, _ in WORK_STATUSES if code != "in_progress"])
def test_only_in_progress_consumes_time_and_every_other_status_pauses(org, project_work, code):
    project = Project.objects.create(workspace=org["workspace"], name="Clock", identifier="CLK") if project_work else None
    issue = ticket(org, project=project, target_minutes=180)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed"})
    start = timezone.now()
    issue = transition(issue, code, start)
    assert issue.target_started_at is None
    issue = transition(issue, "in_progress", start + timedelta(minutes=10))
    first = issue.target_started_at
    pause = first + timedelta(minutes=30, seconds=17)
    issue = transition(issue, code, pause)
    assert issue.target_anchor_at is None
    assert issue.target_calendar["stopped_at"] == pause.isoformat()
    assert issue.target_calendar["remaining_seconds"] == 149 * 60 + 43
    for now in [pause + timedelta(hours=1), pause + timedelta(days=3)]:
        detail = core.deadline_payload(issue, org["employee"], now=now)
        badge = core.deadline_badges([issue.id], issue.workspace, now=now)[str(issue.id)]
        expected = "closed" if code in core.CLOCK_STOP_STATUSES else "paused"
        assert detail["state"] == badge["state"] == expected
        assert detail["stopped_at"] == badge["stopped_at"] == pause.isoformat()
        assert badge["work_clock"]["seconds"] == 30 * 60 + 17
        assert not badge["work_clock"]["running"]
        assert not core.is_overdue(issue, now)
        assert not Issue.objects.filter(pk=issue.pk).filter(core.overdue_q(now)).exists()
    resumed = pause + timedelta(days=3)
    issue = transition(issue, "in_progress", resumed)
    assert issue.target_started_at == first
    assert issue.target_at == resumed + timedelta(seconds=149 * 60 + 43)
    assert not issue.target_calendar.get("stopped_at")
    assert core.deadline_badges([issue.id], issue.workspace, now=resumed)[str(issue.id)]["state"] == "running"


def test_multiple_pauses_preserve_seconds_and_negative_remaining_budget(org):
    issue = ticket(org, target_minutes=60)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed"})
    start = timezone.now()
    issue = transition(issue, "in_progress", start)
    issue = transition(issue, "review", start + timedelta(seconds=43))
    issue = transition(issue, "queued", start + timedelta(minutes=20))
    assert issue.target_calendar["stopped_at"] == (start + timedelta(seconds=43)).isoformat()
    issue = transition(issue, "in_progress", start + timedelta(hours=1))
    assert issue.target_at == start + timedelta(hours=2, seconds=-43)
    late = issue.target_at + timedelta(seconds=23)
    issue = transition(issue, "blocked", late)
    assert issue.target_calendar["remaining_seconds"] == -23
    issue = transition(issue, "in_progress", late + timedelta(days=2))
    assert issue.target_at == late + timedelta(days=2, seconds=-23)
    assert core.is_overdue(issue, late + timedelta(days=2))
    original = issue.target_at
    core._retarget(issue, 60, 120, "ticket", late + timedelta(days=2))
    assert issue.target_at == original + timedelta(hours=1)


def test_clocks_without_budget_exclude_paused_time_and_late_budget_does_not_restart(org):
    issue = ticket(org)
    start = timezone.now()
    issue = transition(issue, "in_progress", start)
    issue = transition(issue, "review", start + timedelta(minutes=5))
    issue = transition(issue, "in_progress", start + timedelta(hours=1))
    issue = transition(issue, "testing", start + timedelta(hours=1, minutes=2))
    detail = core.deadline_payload(issue, org["employee"])
    assert detail["state"] == "paused"
    assert timezone.datetime.fromisoformat(detail["stopped_at"]) - timezone.datetime.fromisoformat(detail["clock_started_at"]) == timedelta(minutes=7)
    issue.target_minutes = 60
    Issue.objects.filter(pk=issue.pk).update(target_minutes=60)
    issue.target_calendar["mode"] = "elapsed"
    core._retarget(issue, None, 60, "ticket", start + timedelta(hours=2))
    assert issue.target_anchor_at is None
    assert issue.target_calendar["remaining_seconds"] == 53 * 60
    issue = transition(issue, "in_progress", start + timedelta(hours=3))
    assert issue.target_at == start + timedelta(hours=3, minutes=53)


def test_reconciliation_pauses_existing_nonrunning_clocks_once_and_only_resumes_in_progress(org):
    start = timezone.now()
    issue = ticket(org, target_minutes=180)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed"})
    issue = transition(issue, "in_progress", start)
    Issue.objects.filter(pk=issue.pk).update(status="review")
    assert core.reconcile_ticket_clocks(start + timedelta(minutes=30)) == {"paused": 1, "resumed": 0}
    assert core.reconcile_ticket_clocks(start + timedelta(minutes=60)) == {"paused": 0, "resumed": 0}
    Issue.objects.filter(pk=issue.pk).update(status="in_progress")
    assert core.reconcile_ticket_clocks(start + timedelta(minutes=90)) == {"paused": 0, "resumed": 1}
    issue.refresh_from_db()
    assert issue.target_at == start + timedelta(minutes=240)


def test_retarget_paused_budget_changes_remaining_time_without_starting_clock(org):
    start = timezone.now()
    issue = ticket(org, target_minutes=60)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed"})
    issue = transition(issue, "in_progress", start)
    issue = transition(issue, "review", start + timedelta(minutes=10, seconds=11))
    before = issue.target_at
    core._retarget(issue, 60, 120, "ticket", start + timedelta(hours=2))
    assert issue.target_anchor_at is None
    assert issue.target_at == before + timedelta(hours=1)
    assert issue.target_calendar["remaining_seconds"] == 109 * 60 + 49


def test_approving_an_extension_while_paused_preserves_the_extended_budget(org):
    grant(org["manager"], "Ticket.Extension.Review")
    start = timezone.now()
    issue = ticket(org, org["employee"], target_minutes=60)
    Issue.objects.filter(pk=issue.pk).update(target_calendar={"mode": "elapsed"})
    issue = transition(issue, "in_progress", start)
    with patch.object(core, "_notify"):
        extension = core.request_extension(org["workspace"], org["employee"], issue.id,
                                           {"minutes": 60, "reason": "تمدید"}, now=start + timedelta(minutes=65))
        issue = transition(issue, "review", start + timedelta(minutes=65))
        core.decide_extension(org["workspace"], org["manager"], extension.id,
                              {"approve": True}, now=start + timedelta(minutes=90))
    issue.refresh_from_db()
    assert issue.target_calendar["remaining_seconds"] == 55 * 60
    assert issue.target_anchor_at is None
    issue = transition(issue, "in_progress", start + timedelta(minutes=120))
    assert issue.target_at == start + timedelta(minutes=175)


def test_csv_elapsed_clock_excludes_paused_time():
    from plane.app.services.work_table_export import native_values
    result = native_values({"item": {}, "deadline": {
        "started_at": "2026-12-12T08:00:00Z", "clock_started_at": "2026-12-12T08:55:00Z",
        "stopped_at": "2026-12-12T09:02:00Z",
    }}, timezone.now(), {}, {})
    assert result["deadline"] == "0:00:07:00"
