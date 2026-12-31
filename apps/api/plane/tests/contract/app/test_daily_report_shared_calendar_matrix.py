"""Daily reports across office boundaries, leave, reassignment, holidays and phone calls."""

from datetime import datetime, timedelta, date

import pytest
from rest_framework.exceptions import ValidationError

from plane.app.services import daily_report_draft, daily_reports, ticket_core
from plane.app.services.ticket_clock import clock_snapshots
from plane.app.services.ticket_work_sessions import day_seconds
from plane.db.models import (
    DailyReportItem,
    TicketWorkSession,
    UserAbsence,
    WorkEvent,
    WorkEventParticipant,
    ActivityConfirmation,
    WorkHoliday,
    PresenceDeclaration,
)
from .test_ticket_eight import D, NOW, at, frozen, org, put_day, ticket, ws, get_day
from .test_shared_work_calendar import shared
from .test_daily_report_work_sources import phone_record

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("offset,minutes", [(0, 510), (1, 510), (2, 510), (3, 510), (4, 510), (5, 240), (6, 0)])
def test_each_weekday_suggests_only_actual_timer_work_and_saves_exact_seconds(shared, offset, minutes):
    user, workspace = shared["employee"], ws(shared)
    day = D + timedelta(days=offset)
    with frozen(at(day, 0)):
        issue = ticket(shared, user, status="in_progress")
    now = at(day, 23)
    assert day_seconds(workspace, user, day, now=now)[issue.id] == minutes * 60
    rows = [row for row in daily_report_draft.suggestions(workspace, user, day, now=now) if row["kind"] != "created"]
    assert bool(rows) == bool(minutes)
    if rows:
        assert rows[0]["worked_seconds"] == minutes * 60
        response = put_day(
            shared,
            user,
            day=day,
            now=now,
            submit=True,
            items=[
                {
                    "kind": "in_progress",
                    "text": "رسیدگی واقعی",
                    "issue_id": str(issue.id),
                    "source_kind": "issue",
                    "source_id": str(issue.id),
                }
            ],
        )
        assert response.status_code == 200, response.data
        saved = response.data["report"]["items"][0]
        assert saved["worked_seconds"] == minutes * 60 and saved["duration_minutes"] == minutes
        assert saved["start_time"] is None and saved["end_time"] is None


def test_continuous_timer_keeps_daily_totals_without_carrying_draft_to_inactive_days(shared):
    user, workspace = shared["employee"], ws(shared)
    wed = D + timedelta(days=4)
    with frozen(at(wed, 14)):
        issue = ticket(shared, user, status="in_progress")
    now = at(D + timedelta(days=7), 11)
    expected = {4: 120, 5: 240, 6: 0, 7: 210}
    for offset, minutes in expected.items():
        day = D + timedelta(days=offset)
        assert day_seconds(workspace, user, day, now=now)[issue.id] == minutes * 60
        rows = daily_report_draft.suggestions(workspace, user, day, now=now)
        # The timer still measures each day's office time, but the new draft
        # policy requires an action on that day rather than a carried timer.
        assert sum(row["worked_seconds"] or 0 for row in rows) == (minutes * 60 if day == wed else 0)


def test_current_day_never_counts_future_office_time_and_completed_time_stays_frozen(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 7, 30)):
        issue = ticket(shared, user, status="in_progress", target_minutes=510)
    assert day_seconds(workspace, user, D, now=at(D, 10, 5))[issue.id] == 155 * 60
    with frozen(at(D, 10, 5)):
        issue.status = "done"
        issue.save()
    assert day_seconds(workspace, user, D, now=at(D, 23))[issue.id] == 155 * 60
    issue.refresh_from_db()
    assert clock_snapshots([issue], workspace, at(D + timedelta(days=1), 14))[issue.id]["seconds"] == 355 * 60


def test_approved_and_cancelled_leave_refresh_deadline_via_real_commit_hooks(
    shared, django_capture_on_commit_callbacks
):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 7, 30)):
        issue = ticket(shared, user, status="in_progress", target_minutes=510)
    with frozen(at(D, 9)), django_capture_on_commit_callbacks(execute=True):
        leave = UserAbsence.objects.create(
            workspace=workspace, user=user, starts_at=at(D, 10), ends_at=at(D, 12), reason="مرخصی", status="scheduled"
        )
    issue.refresh_from_db()
    assert issue.target_at == at(D + timedelta(days=1), 9, 30)
    assert day_seconds(workspace, user, D, now=at(D, 23))[issue.id] == 390 * 60
    with frozen(at(D, 9)), django_capture_on_commit_callbacks(execute=True):
        leave.status = "cancelled"
        leave.save()
    issue.refresh_from_db()
    assert issue.target_at == at(D, 16)
    assert day_seconds(workspace, user, D, now=at(D, 23))[issue.id] == 510 * 60


def test_overlapping_leave_and_event_are_not_subtracted_twice_and_event_is_separate_work(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 7, 30)):
        issue = ticket(shared, user, status="in_progress")
    UserAbsence.objects.create(
        workspace=workspace, user=user, starts_at=at(D, 10), ends_at=at(D, 12), reason="مرخصی", status="scheduled"
    )
    event = WorkEvent.objects.create(
        workspace=workspace, kind="meeting", title="جلسه", starts_at=at(D, 11), ends_at=at(D, 13)
    )
    WorkEventParticipant.objects.create(event=event, user=user)
    ActivityConfirmation.objects.create(
        workspace=workspace, user=user, source_type="event", source_id=event.id, outcome="done", confirmed_at=at(D, 14)
    )
    assert day_seconds(workspace, user, D, now=at(D, 23))[issue.id] == 330 * 60
    rows = daily_report_draft.suggestions(workspace, user, D, now=at(D, 23))
    assert next(row for row in rows if row["source_kind"] == "event")["worked_seconds"] == 120 * 60


def test_reassignment_and_reassignment_back_keep_each_persons_real_intervals(shared):
    first, second, workspace = shared["employee"], shared["colleague"], ws(shared)
    with frozen(at(D, 8)):
        issue = ticket(shared, first, status="in_progress")
    with frozen(at(D, 10)):
        ticket_core._replace_assignee(issue, second)
    with frozen(at(D, 12)):
        ticket_core._replace_assignee(issue, first)
    with frozen(at(D, 14)):
        issue.refresh_from_db()
        issue.status = "todo"
        issue.save()
    assert day_seconds(workspace, first, D, now=at(D, 23))[issue.id] == 240 * 60
    assert day_seconds(workspace, second, D, now=at(D, 23))[issue.id] == 120 * 60


def test_phone_on_friday_uses_form_interval_and_work_picker_returns_the_same_amount(shared):
    day = D + timedelta(days=6)
    user, workspace = shared["employee"], ws(shared)
    issue, _ = phone_record(shared, ticket_phone_date=str(day))
    now = at(day, 13)
    rows = daily_report_draft.suggestions(workspace, user, day, now=now)
    assert rows[0]["worked_seconds"] == 50 * 60 and rows[0]["time_source"] == "phone"
    chosen = next(
        row
        for row in daily_reports.work_options(workspace, user, day=day, now=now)["tickets"]
        if row["id"] == str(issue.id)
    )
    assert chosen["worked_seconds"] == 50 * 60 and chosen["starts_at"].endswith("09:15:00+03:30")
    result = put_day(
        shared, user, day=day, now=now, submit=True, items=[{"kind": "done", "text": "تماس", "issue_id": str(issue.id)}]
    )
    assert result.status_code == 200, result.data
    saved = result.data["report"]["items"][0]
    assert (saved["start_time"], saved["end_time"], saved["worked_seconds"]) == ("09:15", "10:05", 3000)


def test_future_call_is_neither_suggested_nor_recorded_as_performed_work(shared):
    issue, _ = phone_record(shared, ticket_phone_from="15:00", ticket_phone_to="16:00")
    assert daily_report_draft.suggestions(ws(shared), shared["employee"], D, now=NOW) == []
    with pytest.raises(ValidationError):
        daily_reports._clean_items(
            ws(shared),
            shared["employee"],
            D,
            [{"kind": "done", "text": "تماس آینده", "issue_id": str(issue.id)}],
            now=NOW,
        )


def test_future_call_can_be_a_next_step_without_recording_future_work_seconds(shared):
    issue, _ = phone_record(shared, ticket_phone_from='15:00',ticket_phone_to='16:00')
    rows=daily_reports._clean_items(ws(shared),shared['employee'],D,[{
        'kind':'next_step','text':'تماس بعدازظهر','issue_id':str(issue.id)}],now=NOW)
    assert rows[0]['worked_seconds']==0
    assert rows[0]['start_time'] is None and rows[0]['end_time'] is None


def test_submitted_duration_is_a_snapshot_and_is_not_rewritten_by_later_timer_work(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 8)):
        issue = ticket(shared, user, status="in_progress")
    result = put_day(
        shared,
        user,
        now=at(D, 10),
        submit=True,
        items=[{"kind": "in_progress", "text": "رسیدگی", "issue_id": str(issue.id)}],
    )
    assert result.status_code == 200, result.data
    stored = DailyReportItem.objects.get(report_id=result.data["report"]["id"])
    assert stored.worked_seconds == 120 * 60
    assert day_seconds(workspace, user, D, now=at(D, 16))[issue.id] == 480 * 60
    stored.refresh_from_db()
    assert stored.worked_seconds == 120 * 60


def test_office_closing_freezes_overdue_timer_until_next_workday(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 7, 30)):
        issue = ticket(shared, user, status="in_progress", target_minutes=60)
    for now in (at(D, 16), at(D, 23), at(D + timedelta(days=1), 7)):
        assert clock_snapshots([issue], workspace, now)[issue.id]["seconds"] == -450 * 60
    assert clock_snapshots([issue], workspace, at(D + timedelta(days=1), 7, 45))[issue.id]["seconds"] == -465 * 60


@pytest.mark.parametrize("kind", ["official", "custom", "leave"])
def test_full_holiday_or_leave_never_produces_eight_and_half_hours_of_ticket_work(shared, kind):
    user, workspace = shared["employee"], ws(shared)
    day = date(2027, 2, 11) if kind == "official" else D
    with frozen(at(day, 0)):
        issue = ticket(shared, user, status="in_progress")
    if kind == "custom":
        WorkHoliday.objects.create(workspace=workspace, date=day, title="تعطیلی شرکت")
    if kind == "leave":
        UserAbsence.objects.create(
            workspace=workspace,
            user=user,
            starts_at=at(day, 0),
            ends_at=at(day + timedelta(days=1), 0),
            reason="مرخصی روزانه",
            status="scheduled",
        )
    now = at(day, 23)
    assert day_seconds(workspace, user, day, now=now)[issue.id] == 0
    assert not [row for row in daily_report_draft.suggestions(workspace, user, day, now=now) if row["kind"] != "created"]
    response = get_day(shared, user, day=day, now=now)
    assert response.status_code == 200, response.data
    assert response.data["requirement"] in {"off", "not_required"}


def test_presence_declaration_on_a_friday_does_not_run_ticket_timer(shared):
    user, workspace = shared["employee"], ws(shared)
    day = D + timedelta(days=6)
    with frozen(at(day, 8)):
        issue = ticket(shared, user, status="in_progress")
    PresenceDeclaration.objects.create(
        workspace=workspace, user=user, date=day, declared_at=at(day, 9), time_zone="Asia/Tehran", status="active"
    )
    assert day_seconds(workspace, user, day, now=at(day, 23))[issue.id] == 0
    assert not [row for row in daily_report_draft.suggestions(workspace, user, day, now=at(day, 23)) if row["kind"] != "created"]
