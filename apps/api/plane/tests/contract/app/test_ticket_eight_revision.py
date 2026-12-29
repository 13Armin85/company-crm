"""Regression coverage for independent call dates, scoped reports, ownership and leave."""

from datetime import time, timedelta
from unittest.mock import patch

import pytest

from plane.app.services import report_sources
from plane.app.services.entity_view_export import jalali
from plane.app.services.task_visibility import current_assignee_q
from plane.app.services.ticket_clock import save_leave_absence, clock_snapshots
from plane.app.services.work_table_columns import ticket_date_search
from django.test import TestCase
from rest_framework.test import APIClient
from plane.db.models import EntityEvent, EntityRecord, Issue, User, UserAbsence, WorkSchedule, WorkScheduleDay, WorkScheduleException
from .test_ticket_eight import org, ticket, ws, get_day, put_day, item, at, D
from .test_entity_engine import engine
from .test_flat_work_tables import response, ids

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_authorized_report_text_survives_inaccessible_ticket(org):
    employee = org["employee"]
    issue = ticket(org, employee, name="private title")
    assert put_day(org, employee, submit=True, items=[item(text="saved narrative", issue_id=str(issue.id))]).status_code == 200
    with patch("plane.app.services.daily_reports._ticket_labels", return_value={}):
        day = get_day(org, org["manager"], user=str(employee.id))
    assert day.status_code == 200
    entry = day.data["report"]["items"][0]
    assert entry["text"] == "saved narrative" and entry["issue"]["hidden"]
    assert entry["issue"]["id"] is None and not entry["source_id"]
    assert not day.data["can"]["edit"]
    assert get_day(org, org["outsider"], user=str(employee.id)).status_code == 404


def test_my_tickets_requires_current_assignment(org):
    me = org["employee"]
    mine = ticket(org, org["colleague"], creator=me)
    received = ticket(org, me, creator=org["colleague"])
    secret = ticket(org, org["outsider"])
    result = response(org, user="employee", view="mine", tab="unreferred", include_counts="true")
    assert ids(result) == {str(received.id)}
    assert result.data["tab_counts"]["unreferred"] == 1
    assert not Issue.objects.filter(current_assignee_q([me.id]), pk__in=[mine.id, secret.id]).exists()


def test_phone_ticket_separates_requested_day_from_call(engine):
    workspace, actor, client = engine
    with patch("plane.app.services.ticket_core.customers_of", return_value=[{"id": str(actor.id)}]), patch(
        "plane.app.services.support_activities.create"
    ) as activity:
        response = client.post(
            f"/api/workspaces/{workspace.slug}/engine/entities/ticket/records/",
            {"subtype": "ticket-phone", "values": {
                "title": "Call", "ticket_phone_reason": "guidance", "ticket_call_date": "2027-01-12",
                "ticket_phone_date": "2027-01-09", "ticket_phone_from": "09:15", "ticket_phone_to": "10:05",
            }}, format="json"
        )
    assert response.status_code == 201, response.data
    issue = Issue.objects.get(id=response.data["id"])
    row = EntityRecord.objects.get(source_id=issue.id)
    assert row.data["ticket_call_date"] == "2027-01-12" and row.data["ticket_phone_date"] == "2027-01-09"
    assert activity.call_args.args[2]["starts_at"].startswith("2027-01-09")
    assert ticket_date_search(jalali("2027-01-12")) == "2027-01-12"
    assert report_sources.validate(report_sources.PHONE_TICKETS, {})["group_by"] == ["ticket_date"]
    result = report_sources.run(
        workspace, actor, "phone_tickets", {"columns": ["title", "ticket_date"], "group_by": []},
        now=at(D, 12),
    )
    assert result["rows"][0]["cells"] == ["Call", jalali("2027-01-12")]
    table = client.get(
        f"/api/workspaces/{workspace.slug}/tasks/table/",
        {"tabs": "unified", "q": jalali("2027-01-12")},
    )
    assert table.status_code == 200 and table.data["results"][0]["item"]["ticket_date"] == "2027-01-12"
    outsider = User.objects.create_user(email="call-outsider@example.test", username="call-outsider")
    denied = APIClient()
    denied.force_authenticate(outsider)
    assert denied.get(f"/api/workspaces/{workspace.slug}/tickets/{issue.id}/core/").status_code in {403, 404}
    changed = client.patch(
        f"/api/workspaces/{workspace.slug}/engine/entities/ticket/records/{issue.id}/",
        {"revision": response.data["revision"], "values": {"ticket_call_date": "2027-01-13"}},
        format="json",
    )
    assert changed.status_code == 200, changed.data
    change = EntityEvent.objects.get(record_id=issue.id, event_type="ticket.field_changed", field="ticket_call_date")
    assert change.before == "2027-01-12" and change.after == "2027-01-13" and change.created_by_id == actor.id
    row.refresh_from_db()
    row.data.pop("ticket_call_date")
    row.save()
    unrecorded = report_sources.run(workspace, actor, "phone_tickets", {"columns": ["ticket_date"], "group_by": []})
    assert unrecorded["rows"][0]["cells"] == ["تاریخ ثبت نشده"]


def test_approved_retroactive_leave_changes_clock_once_and_keeps_status(org):
    user, workspace = org["employee"], ws(org)
    start, now = at(D, 8), at(D, 15)
    issue = ticket(org, user, status="in_progress")
    Issue.objects.filter(pk=issue.pk).update(
        target_started_at=start, target_anchor_at=start, target_anchor_minutes=480,
        target_at=at(D, 16), target_calendar={"mode": "working", "user_id": str(user.id)},
    )
    issue.refresh_from_db()
    absence = UserAbsence(
        workspace=workspace, user=user, starts_at=start, ends_at=at(D, 12),
        status=UserAbsence.Status.SCHEDULED, reason="leave",
    )
    with patch("django.utils.timezone.now", return_value=now), TestCase.captureOnCommitCallbacks(execute=True):
        before = clock_snapshots([issue], workspace, now)[issue.id]
        save_leave_absence(absence, org["manager"])
        save_leave_absence(absence, org["manager"])
        after = clock_snapshots([issue], workspace, now)[issue.id]
    assert after["seconds"] - before["seconds"] == 4 * 3600
    assert EntityEvent.objects.filter(record_id=issue.id, event_type="ticket.leave_adjusted").count() == 1
    issue.refresh_from_db()
    assert issue.status == "in_progress" and issue.target_at == at(D, 16)


def test_clock_intersects_breaks_holidays_and_only_approved_leave(org):
    user, workspace = org["employee"], ws(org)
    sunday, monday = D + timedelta(days=1), D + timedelta(days=2)
    schedule = WorkSchedule.objects.create(workspace=workspace, scope="person", user=user, effective_from=D)
    for weekday in (0, 1, 2, 5, 6):
        WorkScheduleDay.objects.create(
            schedule=schedule, weekday=weekday, is_working=True, start_time=time(7, 30), end_time=time(16),
            breaks=[{"start": "13:00", "end": "13:30"}],
        )
    WorkScheduleDay.objects.create(
        schedule=schedule, weekday=3, is_working=True, start_time=time(8), end_time=time(12)
    )
    WorkScheduleException.objects.create(
        workspace=workspace, user=user, date_from=sunday, date_to=sunday, is_working=False, reason="تعطیل",
    )
    issue = ticket(org, user, status="in_progress")
    start = at(D, 10)
    Issue.objects.filter(pk=issue.pk).update(target_started_at=start, target_calendar={"mode": "working"})
    issue.refresh_from_db()
    from plane.db.models import TicketWorkSession
    TicketWorkSession.objects.filter(issue=issue).update(starts_at=start)
    now = at(monday, 14)
    def elapsed():
        return clock_snapshots([issue], workspace, now)[issue.id]["seconds"]
    baseline = elapsed()
    assert baseline == 11 * 3600 + 30 * 60
    with patch("django.utils.timezone.now", return_value=now):
        for who, day, a, b, status in (
            (org["colleague"], monday, 8, 12, "scheduled"),
            (user, sunday, 8, 12, "scheduled"),
            (user, monday, 8, 12, "pending"),
            (user, monday, 8, 12, "cancelled"),
        ):
            UserAbsence.objects.create(
                workspace=workspace, user=who, starts_at=at(day, a), ends_at=at(day, b), status=status, reason="آزمون",
            )
        assert elapsed() == baseline
        save_leave_absence(UserAbsence(
            workspace=workspace, user=user, starts_at=at(monday, 12), ends_at=at(monday, 14),
            status="scheduled", reason="آزمون",
        ), org["manager"])
        assert elapsed() == baseline - 90 * 60
    assert EntityEvent.objects.filter(record_id=issue.id, event_type="ticket.leave_adjusted").count() == 1


def test_retroactive_leave_corrects_work_before_the_current_anchor(org):
    from plane.db.models import TicketWorkSession

    user, workspace = org["employee"], ws(org)
    start, anchor, now = at(D, 8), at(D, 13), at(D, 15)
    issue = ticket(org, user, status="in_progress")
    Issue.objects.filter(pk=issue.pk).update(
        target_started_at=start, target_anchor_at=anchor, target_anchor_minutes=300, target_at=at(D, 16),
        target_calendar={"mode": "working", "user_id": str(user.id), "anchor_seconds": 300 * 60},
    )
    TicketWorkSession.objects.filter(issue=issue).update(starts_at=start, ends_at=at(D, 11))
    issue.refresh_from_db()
    absence = UserAbsence(
        workspace=workspace, user=user, starts_at=at(D, 10), ends_at=at(D, 12),
        status=UserAbsence.Status.SCHEDULED, reason="leave",
    )
    with patch("django.utils.timezone.now", return_value=now), TestCase.captureOnCommitCallbacks(execute=True):
        before = clock_snapshots([issue], workspace, now)[issue.id]["seconds"]
        save_leave_absence(absence, org["manager"])
        issue.refresh_from_db()
        assert clock_snapshots([issue], workspace, now)[issue.id]["seconds"] == before + 3600
        assert issue.target_at == at(D, 16)
        absence.status = UserAbsence.Status.CANCELLED
        save_leave_absence(absence, org["manager"])
        issue.refresh_from_db()
        assert clock_snapshots([issue], workspace, now)[issue.id]["seconds"] == before
    correction = EntityEvent.objects.get(record_id=issue.id, event_type="ticket.leave_adjusted")
    assert correction.metadata["corrected_seconds"] == 3600 and correction.after - correction.before == 60
