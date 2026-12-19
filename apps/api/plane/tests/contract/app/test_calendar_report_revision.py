"""Company calendar, historical work and permanently editable daily reports."""

from datetime import timedelta

import pytest

from plane.app.services import daily_report_draft, daily_reports, ticket_work_sessions
from plane.db.models import (
    OrganizationRole,
    UserOrganizationRole,
    OrganizationUnitMember,
    TicketWorkSession,
    WorkEvent,
    WorkEventParticipant,
    UserAbsence,
)
from .test_ticket_eight import D, NOW, at, client_for, frozen, grant, org, put_day, get_day, ticket, ws, url
from .test_shared_work_calendar import shared

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_old_report_can_be_created_saved_edited_and_submitted_without_lock(shared):
    user = shared["employee"]
    now = at(D + timedelta(days=100), 11)
    result = put_day(shared, user, day=D, now=now, submit=False, items=[{"kind": "done", "text": "کار روز گذشته"}])
    assert result.status_code == 200, result.data
    assert result.data["report"]["items"][0]["text"] == "کار روز گذشته"
    assert not result.data["locked"] and result.data["can"]["edit"]
    assert result.data["editable_until"] is None
    result = put_day(
        shared, user, day=D, now=now, revision=1, submit=True, items=[{"kind": "done", "text": "اصلاح کار قدیمی"}]
    )
    assert result.status_code == 200 and result.data["report"]["status"] == "submitted"
    result = put_day(
        shared, user, day=D, now=now, revision=2, submit=False, items=[{"kind": "done", "text": "ذخیرهٔ اصلاح"}]
    )
    assert result.status_code == 200 and result.data["report"]["items"][0]["text"] == "ذخیرهٔ اصلاح"
    assert result.data["report"]["first_submitted_at"]


def test_completed_legacy_ticket_with_proven_uninterrupted_interval_appears_yesterday(shared):
    user, workspace = shared["employee"], ws(shared)
    with frozen(at(D, 7, 30)):
        issue = ticket(shared, user, status="in_progress")
    with frozen(at(D, 16)):
        issue.status = "done"
        issue.save()
    TicketWorkSession.objects.filter(issue=issue).delete(soft=False)
    now = at(D + timedelta(days=1), 11)
    worked = ticket_work_sessions.day_seconds(workspace, user, D, now=now)
    assert worked[issue.id] == 510 * 60
    rows = daily_report_draft.suggestions(workspace, user, D, now=now)
    assert rows[0]["worked_seconds"] == 510 * 60


def test_historical_draft_offers_old_assigned_tickets_without_inventing_time(shared):
    user = shared["employee"]
    with frozen(at(D - timedelta(days=60), 10)):
        old = ticket(shared, user, status="todo")
    now = at(D + timedelta(days=1), 11)
    with frozen(now):
        future = ticket(shared, user, status="todo")
        response = client_for(user).get(url(shared, f"daily-reports/day/{D}/draft/"))
        options = client_for(user).get(url(shared, "daily-reports/options/"), {"date": str(D)})
    assert response.status_code == 200, response.data
    rows = {row["source_id"]: row for row in response.data["suggestions"]}
    assert str(old.id) in rows and str(future.id) not in rows
    assert rows[str(old.id)]["worked_seconds"] == 0 and rows[str(old.id)]["unmeasured"]
    assert str(old.id) in {row["id"] for row in options.data["tickets"]}


def test_company_calendar_is_common_and_personal_events_and_leave_stay_private(shared):
    user, other, workspace = shared["employee"], shared["outsider"], ws(shared)
    public = WorkEvent.objects.create(
        workspace=workspace,
        kind="meeting",
        title="جلسهٔ شرکت",
        visibility="company",
        private_note="یادداشت خصوصی",
        starts_at=at(D, 9),
        ends_at=at(D, 10),
        created_by=user,
    )
    private = WorkEvent.objects.create(
        workspace=workspace, kind="meeting", title="جلسهٔ خصوصی", starts_at=at(D, 10), ends_at=at(D, 11), created_by=user
    )
    for event in [public, private]:
        WorkEventParticipant.objects.create(event=event, user=user)
    UserAbsence.objects.create(
        workspace=workspace, user=user, starts_at=at(D, 12), ends_at=at(D, 13), reason="مرخصی شخصی"
    )
    with frozen(NOW):
        responses = [
            client_for(who).get(url(shared, "work-calendar/"), {"scope": "company", "start": str(D), "end": str(D)})
            for who in [user, other]
        ]
    assert all(row.status_code == 200 for row in responses)
    own, colleague = [row.data for row in responses]
    assert own["scope"] == colleague["scope"] == "company"
    assert own["days"] == colleague["days"]
    assert {row["id"] for row in own["events"]} == {str(public.id), str(private.id)}
    assert not colleague["events"]
    assert own["absences"] and not colleague["absences"]


def test_company_work_hours_cannot_be_changed_with_a_delegated_schedule_permission(shared):
    user = shared["employee"]
    grant(user, "WorkSchedule.ManageDefaults")
    week = [{"weekday": i, "is_working": i != 4, "start": "09:00", "end": "15:00"} for i in range(7)]
    payload = {"scope": "company", "effective_from": str(D + timedelta(days=1)), "reason": "ساعت شرکت", "days": week}
    with frozen(NOW):
        assert client_for(user).post(url(shared, "work-calendar/defaults/"), payload, format="json").status_code == 403
        response = client_for(shared["admin"]).post(url(shared, "work-calendar/defaults/"), payload, format="json")
    assert response.status_code == 201, response.data


def test_holiday_permission_is_independent_and_closure_is_shared(shared):
    user, other = shared["employee"], shared["outsider"]
    grant(user, "WorkCalendar.Holiday.Manage")
    day = D + timedelta(days=1)
    payload = {"date": str(day), "title": "تعطیلی شرکت", "is_active": True}
    with frozen(NOW):
        assert client_for(other).post(url(shared, "work-calendar/holidays/"), payload, format="json").status_code == 403
        saved = client_for(user).post(url(shared, "work-calendar/holidays/"), payload, format="json")
        assert saved.status_code == 200, saved.data
        calendars = [
            client_for(who)
            .get(url(shared, "work-calendar/"), {"scope": "company", "start": str(day), "end": str(day)})
            .data
            for who in [user, other]
        ]
    assert all(row["days"][0]["is_working"] is False for row in calendars)
    assert calendars[0]["holidays"] == calendars[1]["holidays"]


def test_three_team_tabs_follow_active_organization_roles(shared):
    workspace = ws(shared)
    role = OrganizationRole.objects.create(workspace=workspace, name="برنامه‌نویسان شهرسازی")
    finance = OrganizationRole.objects.create(workspace=workspace, name="برنامه نویس مالی")
    membership = UserOrganizationRole.objects.create(workspace=workspace, user=shared["employee"], role=role)
    UserOrganizationRole.objects.create(workspace=workspace, user=shared["colleague"], role=finance)
    client = client_for(shared["admin"])
    with frozen(NOW):
        response = client.get(url(shared, "dashboard/team/"), {"group": "urban"})
        assert response.status_code == 200, response.data
        assert [row["name"] for row in response.data["filters"]["tabs"]] == [
            "همه",
            "برنامه نویسان شهرسازی",
            "برنامه نویسان مالی اداری",
        ]
        assert str(shared["employee"].id) in {row["id"] for row in response.data["cards"]}
        assert str(shared["colleague"].id) not in {row["id"] for row in response.data["cards"]}
        financial = client.get(url(shared, "dashboard/team/"), {"group": "finance"})
        assert str(shared["colleague"].id) in {row["id"] for row in financial.data["cards"]}
        assert str(shared["employee"].id) not in {row["id"] for row in financial.data["cards"]}
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        response = client.get(url(shared, "dashboard/team/"), {"group": "urban"})
    assert not response.data["cards"]


def test_programming_role_roster_includes_busy_and_role_only_members(shared):
    workspace = ws(shared)
    role = OrganizationRole.objects.create(workspace=workspace, name="برنامه نویسان شهرسازی")
    for who in [shared["employee"], shared["outsider"]]:
        UserOrganizationRole.objects.create(workspace=workspace, user=who, role=role)
    OrganizationUnitMember.objects.filter(user=shared["outsider"]).delete()
    with frozen(NOW):
        ticket(shared, shared["employee"], status="in_progress")
        client = client_for(shared["admin"])
        response = client.get(url(shared, "dashboard/team/"), {"group": "urban"})
        assert response.status_code == 200, response.data
        ids = {row["id"] for row in response.data["cards"]}
        assert {str(shared["employee"].id), str(shared["outsider"].id)} <= ids
        assert client.get(url(shared, f"dashboard/team/members/{shared['outsider'].id}/")).status_code == 200


def test_legacy_company_event_requires_membership_even_for_detail_and_copy(shared):
    from plane.app.services.work_event_widget import copy_event
    from rest_framework.exceptions import PermissionDenied

    workspace, user, other = ws(shared), shared["employee"], shared["outsider"]
    grant(other, "WorkEvent.Create")
    event = WorkEvent.objects.create(
        workspace=workspace,
        kind="meeting",
        title="جلسهٔ عمومی",
        visibility="company",
        private_note="یادداشت خصوصی سازنده",
        starts_at=at(D, 9),
        ends_at=at(D, 10),
        created_by=user,
    )
    WorkEventParticipant.objects.create(event=event, user=user)
    with frozen(NOW):
        client = client_for(other)
        assert client.get(url(shared, f"work-calendar/events/{event.id}/")).status_code == 403
        with pytest.raises(PermissionDenied):
            copy_event(workspace, other, event.id, {"date": str(D + timedelta(days=1))})
        WorkEventParticipant.objects.create(event=event, user=other)
        assert client.get(url(shared, f"work-calendar/events/{event.id}/")).status_code == 200
        copied = copy_event(workspace, other, event.id, {"date": str(D + timedelta(days=1))})
    assert copied.visibility == "personal"
    event.refresh_from_db()
    assert event.private_note == "یادداشت خصوصی سازنده"


def test_idle_tab_uses_workload_not_custom_card_color_and_intersects_role(shared):
    from plane.db.models import DashboardTeamSettings

    workspace = ws(shared)
    role = OrganizationRole.objects.create(workspace=workspace, name="برنامه نویس مالی")
    for who in [shared["employee"], shared["colleague"]]:
        UserOrganizationRole.objects.create(workspace=workspace, user=who, role=role)
    DashboardTeamSettings.objects.update_or_create(workspace=workspace, user=shared["admin"], defaults={
        "rules": [{"metric": "in_progress", "op": "gte", "value": 0, "color": "blue", "label": "سفارشی"}],
    })
    with frozen(NOW):
        ticket(shared, shared["employee"], status="in_progress")
        client = client_for(shared["admin"])
        all_people = client.get(url(shared, "dashboard/team/"), {"group": "finance"})
        idle = client.get(url(shared, "dashboard/team/"), {"group": "finance", "availability": "idle"})
    assert {row["id"] for row in all_people.data["cards"]} == {str(shared["employee"].id), str(shared["colleague"].id)}
    assert [row["id"] for row in idle.data["cards"]] == [str(shared["colleague"].id)]
    assert all(row["in_progress_count"] == 0 for row in idle.data["cards"])


def test_company_visibility_input_cannot_broadcast_and_manager_keeps_access(shared):
    from plane.app.services.work_calendar_actions import create_event, can_view_event_details

    user, workspace = shared["employee"], ws(shared)
    with frozen(NOW):
        event, _ = create_event(workspace, user, {
            "kind": "meeting", "title": "جلسهٔ محدود", "visibility": "company",
            "starts_at": at(D, 9).isoformat(), "ends_at": at(D, 10).isoformat(),
            "participant_ids": [str(user.id)],
        })
        assert event.visibility == "personal"
        assert can_view_event_details(shared["manager"], event, workspace)
        assert not can_view_event_details(shared["outsider"], event, workspace)
