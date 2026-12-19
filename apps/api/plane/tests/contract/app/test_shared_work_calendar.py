"""Shared rollout, exact daily intervals, leave, privacy and creator notifications."""

from datetime import date, time, timedelta
from unittest.mock import patch

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.exceptions import PermissionDenied

from plane.app.services import daily_report_draft, daily_reports, ticket_core, work_calendar_actions
from plane.app.services.shared_calendar import official_holidays
from plane.app.services.ticket_clock import clock_snapshots, refresh_deadlines
from plane.app.services.ticket_work_sessions import day_seconds
from plane.app.services.work_calendar import schedule_for
from plane.app.services.work_holidays import save as save_holiday
from plane.app.services.work_time import duration_budget
from plane.db.models import (
    IssueAssignee,
    IssueComment,
    Notification,
    SurfaceConfiguration,
    TicketWorkSession,
    UserAbsence,
    WorkEvent,
    WorkEventParticipant,
)
from .test_ticket_eight import D, NOW, at, client_for, frozen, grant, org, ticket, ws

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture
def shared(org):
    SurfaceConfiguration.objects.filter(workspace=ws(org), code="work-calendar").update(
        definition={"shared_from": D.isoformat()}
    )
    return org


def test_shared_schedule_uses_date_boundary_and_iran_official_days(shared):
    workspace, user = ws(shared), shared["employee"]
    old = schedule_for(user, D - timedelta(days=1), workspace)
    assert old.working and old.start == time(8) and old.end == time(16)
    for offset in range(5):
        day = schedule_for(user, D + timedelta(days=offset), workspace)
        assert day.start == time(7, 30) and day.end == time(16)
        assert sum((b - a).total_seconds() for a, b in day.intervals(at(D, 0).tzinfo)) == 510 * 60
    thu = schedule_for(user, D + timedelta(days=5), workspace)
    assert (thu.start, thu.end) == (time(8), time(12))
    assert not schedule_for(user, D + timedelta(days=6), workspace).working
    holiday = schedule_for(user, date(2027, 2, 11), workspace)
    assert not holiday.working and "انقلاب" in holiday.reason
    assert official_holidays()["years"] == [1405, 1406]
    assert duration_budget({"days": 1, "hours": 0}, workspace, user, at(D, 8)) == 510
    assert duration_budget({"days": 1, "hours": 0}, workspace, user, at(D + timedelta(days=5), 8)) == 510


def test_thursday_consumes_four_hours_of_a_full_day_budget(shared):
    from plane.app.services.work_calendar import add_available_time

    workspace, user = ws(shared), shared["employee"]
    thursday = at(D + timedelta(days=5), 8)
    minutes = duration_budget({"days": 2, "hours": 0}, workspace, user, thursday)
    assert minutes == 1020
    assert add_available_time(user, thursday, minutes, workspace) == at(D + timedelta(days=8), 12)
    assert duration_budget({"days": 0, "hours": 4}, workspace, user, thursday) == 240


def test_multiday_overlapping_tickets_keep_independent_exact_daily_seconds(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 7, 30)):
        first = ticket(shared, user, status="in_progress")
        second = ticket(shared, user, status="in_progress")
    for offset in (0, 1, 2):
        day = D + timedelta(days=offset)
        result = day_seconds(workspace, user, day, now=at(day, 18))
        assert result[first.id] == result[second.id] == 510 * 60
        suggestions = [row for row in daily_report_draft.suggestions(workspace, user, day, now=at(day, 18)) if row["kind"] != "created"]
        assert {row["source_id"] for row in suggestions} == {str(first.id), str(second.id)}
        assert all(row["worked_seconds"] == 510 * 60 and row["time_source"] == "timer" for row in suggestions)
    with frozen(at(D + timedelta(days=2), 12, 15)):
        first.status = "todo"
        first.save()
    result = day_seconds(workspace, user, D + timedelta(days=2), now=at(D + timedelta(days=2), 18))
    assert result[first.id] == 285 * 60 and result[second.id] == 510 * 60
    assert day_seconds(workspace, user, D + timedelta(days=6), now=at(D + timedelta(days=6), 18)).get(second.id) == 0


def test_leave_pauses_clock_and_shifts_deadline_without_resetting_work(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 7, 30)):
        issue = ticket(shared, user, status="in_progress", target_minutes=510)
    assert issue.target_at == at(D, 16)
    absence = UserAbsence.objects.create(
        workspace=workspace, user=user, starts_at=at(D, 10), ends_at=at(D, 12), reason="مرخصی", status="scheduled"
    )
    refresh_deadlines(workspace, [user.id])
    issue.refresh_from_db()
    assert issue.target_at == at(D + timedelta(days=1), 9, 30)
    assert day_seconds(workspace, user, D, now=at(D, 18))[issue.id] == 390 * 60
    clock = clock_snapshots([issue], workspace, at(D, 11))[issue.id]
    assert clock["seconds"] == 360 * 60
    from datetime import datetime

    assert datetime.fromisoformat(clock["windows"][0][0]) == at(D, 12)
    evening = clock_snapshots([issue], workspace, at(D, 19))[issue.id]
    assert evening["seconds"] == 120 * 60
    absence.status = "cancelled"
    absence.save()
    refresh_deadlines(workspace, [user.id])
    issue.refresh_from_db()
    assert issue.target_at == at(D, 16)


def test_holiday_permission_and_company_wide_effect(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(NOW):
        with pytest.raises(PermissionDenied):
            save_holiday(workspace, user, {"date": str(D), "title": "تعطیلی شرکت"})
        grant(user, "WorkCalendar.Holiday.Manage")
        save_holiday(workspace, user, {"date": str(D), "title": "تعطیلی شرکت"})
        assert not schedule_for(shared["colleague"], D, workspace).working
        save_holiday(workspace, user, {"date": str(D), "title": "لغو تعطیلی", "is_active": False})
        assert schedule_for(shared["colleague"], D, workspace).working


def test_creator_selects_peer_and_only_participants_and_upstream_see_event(shared):
    workspace = ws(shared)
    creator = shared["employee"]
    peer = shared["colleague"]
    grant(creator, "WorkEvent.Create")
    with frozen(NOW):
        event, warnings = work_calendar_actions.create_event(
            workspace,
            creator,
            {
                "kind": "meeting",
                "title": "جلسهٔ محدود",
                "starts_at": at(D, 12).isoformat(),
                "ends_at": at(D, 13).isoformat(),
                "participant_ids": [str(peer.id)],
                "reason": "هماهنگی",
            },
            None,
        )
        assert work_calendar_actions.can_view_event_details(peer, event, workspace)
        assert work_calendar_actions.can_view_event_details(shared["manager"], event, workspace)
        assert work_calendar_actions.can_view_event_details(shared["upper"], event, workspace)
        assert not work_calendar_actions.can_view_event_details(shared["outsider"], event, workspace)
        path = f"/api/workspaces/{workspace.slug}/work-calendar/events/{event.id}/"
        assert client_for(shared["outsider"]).get(path).status_code == 403
        own = client_for(shared["manager"]).get(
            f"/api/workspaces/{workspace.slug}/work-calendar/", {"start": str(D), "end": str(D)}
        )
        assert own.status_code == 200 and str(event.id) in {row["id"] for row in own.data["events"]}


def test_report_ignores_forged_timer_and_generic_intervals(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 8)):
        issue = ticket(shared, user, status="in_progress")
    cleaned = daily_reports._clean_items(
        workspace,
        user,
        D,
        [
            {
                "kind": "in_progress",
                "text": "رسیدگی",
                "issue_id": str(issue.id),
                "worked_seconds": 999999,
                "start_time": "01:00",
                "end_time": "23:00",
            }
        ],
        now=at(D, 10, 15),
    )
    assert cleaned[0]["worked_seconds"] == 135 * 60 and cleaned[0]["time_source"] == "timer"
    assert cleaned[0]["start_time"] is None and cleaned[0]["end_time"] is None


def test_note_and_correspondence_notify_creator_without_copying_private_text(
    shared, django_capture_on_commit_callbacks
):
    issue = ticket(shared, shared["employee"], creator=shared["employee"])
    with django_capture_on_commit_callbacks(execute=True):
        IssueComment.objects.create(
            workspace=ws(shared),
            issue=issue,
            actor=shared["manager"],
            access="INTERNAL",
            comment_html="<p>private secret</p>",
        )
        IssueComment.objects.create(
            workspace=ws(shared),
            issue=issue,
            actor=shared["manager"],
            access="EXTERNAL",
            comment_html="<p>external body</p>",
        )
    notifications = Notification.objects.filter(
        receiver=shared["employee"], entity_identifier=issue.id, sender="crm:ticket:comment"
    )
    assert notifications.count() == 2
    assert all(not row.message_stripped for row in notifications)


def test_clock_projection_query_count_is_bounded_for_many_tickets(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 8)):
        issues = [ticket(shared, user, status="in_progress", target_minutes=510) for _ in range(8)]
    with CaptureQueriesContext(connection) as captured:
        clocks = clock_snapshots(issues, workspace, at(D, 9))
    assert len(clocks) == 8 and all(row["seconds"] == 450 * 60 for row in clocks.values())
    assert len(captured) < 16
    with CaptureQueriesContext(connection) as captured:
        badges = ticket_core.deadline_badges([row.id for row in issues], workspace, at(D, 9))
    assert len(badges) == 8 and len(captured) < 20


def test_phone_report_always_recalls_the_saved_call_interval(shared):
    from .test_daily_report_work_sources import phone_record

    issue, _ = phone_record(shared)
    cleaned = daily_reports._clean_items(
        ws(shared),
        shared["employee"],
        D,
        [{"kind": "done", "text": "تماس", "issue_id": str(issue.id), "start_time": "01:00", "end_time": "02:00"}],
        now=NOW,
    )
    assert cleaned[0]["time_source"] == "phone" and cleaned[0]["worked_seconds"] == 50 * 60
    assert cleaned[0]["start_time"] == time(9, 15) and cleaned[0]["end_time"] == time(10, 5)


def test_pause_resume_retains_seconds_and_no_weekend_consumption(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 8)):
        issue = ticket(shared, user, status="in_progress", target_minutes=510)
    with frozen(at(D, 9) + timedelta(seconds=17)):
        issue.status = "todo"
        issue.save()
    issue.refresh_from_db()
    assert issue.target_calendar["remaining_seconds"] == 450 * 60 - 17
    with frozen(at(D + timedelta(days=1), 8)):
        issue.status = "in_progress"
        issue.save()
    issue.refresh_from_db()
    snapshot = clock_snapshots([issue], workspace, at(D + timedelta(days=1), 9))[issue.id]
    assert snapshot["seconds"] == 390 * 60 - 17
    assert day_seconds(workspace, user, D, now=at(D, 18))[issue.id] == 60 * 60 + 17


def test_policy_activation_is_idempotent_and_preserves_sessions(shared):
    from django.core.management import call_command

    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 8)):
        issue = ticket(shared, user, status="in_progress", target_minutes=510)
    before = TicketWorkSession.objects.filter(issue=issue).count()
    with frozen(NOW):
        call_command("activate_shared_calendar", verbosity=0)
        issue.refresh_from_db()
        target = issue.target_at
        call_command("activate_shared_calendar", verbosity=0)
    issue.refresh_from_db()
    assert issue.target_at == target and issue.target_calendar["shared_policy_v1"] is True
    assert TicketWorkSession.objects.filter(issue=issue).count() == before


def test_leave_is_visible_to_self_and_upstream_but_not_unrelated_colleague(shared):
    workspace, user = ws(shared), shared["employee"]
    UserAbsence.objects.create(
        workspace=workspace, user=user, starts_at=at(D, 10), ends_at=at(D, 12), reason="مرخصی شخصی", status="scheduled"
    )
    path = f"/api/workspaces/{workspace.slug}/work-calendar/"
    with frozen(NOW):
        for viewer in (user, shared["manager"], shared["upper"]):
            data = client_for(viewer).get(path, {"start": str(D), "end": str(D)}).data
            assert any(row["user_id"] == str(user.id) for row in data["absences"])
        peer = client_for(shared["colleague"]).get(path, {"user": str(user.id), "start": str(D), "end": str(D)}).data
    assert peer["restricted"] and "absences" not in peer
