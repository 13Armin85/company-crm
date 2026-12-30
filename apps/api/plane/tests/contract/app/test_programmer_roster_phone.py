from datetime import timedelta

import pytest

from plane.db.models import DailyReportItem, OrganizationRole, UserOrganizationRole, OrganizationUnitMember, WorkspaceMember
from plane.app.services import daily_report_draft, daily_reports
from .test_ticket_eight import D, NOW, at, client_for, frozen, org, put_day, get_day, ticket, ws, url
from .test_shared_work_calendar import shared
from .test_daily_report_work_sources import phone_record

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_team_contains_all_active_programmers_only_even_busy_or_without_chart_membership(shared):
    workspace = ws(shared)
    urban = OrganizationRole.objects.create(workspace=workspace, name="برنامه نویس شهرسازی")
    finance = OrganizationRole.objects.create(workspace=workspace, name="برنامه نویس مالی")
    disabled = OrganizationRole.objects.create(workspace=workspace, name="برنامه نویسان مالی اداری", is_active=False)
    for who, role in [("employee", urban), ("employee", finance), ("outsider", finance), ("colleague", finance), ("hourly", disabled)]:
        UserOrganizationRole.objects.create(workspace=workspace, user=shared[who], role=role)
    OrganizationUnitMember.objects.filter(user=shared["outsider"]).delete()
    WorkspaceMember.objects.filter(workspace=workspace, member=shared["colleague"]).update(is_active=False)
    with frozen(NOW):
        ticket(shared, shared["employee"], status="in_progress")
        client = client_for(shared["admin"])
        all_people = client.get(url(shared, "dashboard/team/"))
        assert all_people.status_code == 200
        cards = all_people.data["cards"]
        assert len(cards) == 2
        assert {card["id"] for card in cards} == {str(shared["employee"].id), str(shared["outsider"].id)}
        assert client.get(url(shared, "dashboard/team/"), {"group": "finance"}).data["cards"] == cards
        idle = client.get(url(shared, "dashboard/team/"), {"availability": "idle"})
        assert [card["id"] for card in idle.data["cards"]] == [str(shared["outsider"].id)]
        assert client.get(url(shared, f"dashboard/team/members/{shared['manager'].id}/")).status_code == 404


def test_phone_draft_has_own_section_and_saved_interval_survives_reload(shared):
    user, workspace = shared["employee"], ws(shared)
    issue, _ = phone_record(shared)
    now = at(D + timedelta(days=2), 11)
    suggestions = daily_report_draft.suggestions(workspace, user, D, now=now)
    call = next(row for row in suggestions if row["source_id"] == str(issue.id))
    assert call["kind"] == "phone" and call["worked_seconds"] == 50 * 60
    result = put_day(shared, user, day=D, now=now, submit=False, items=[{
        "kind": "phone", "text": call["text"], "issue_id": str(issue.id),
        "source_kind": "issue", "source_id": str(issue.id),
        "start_time": "01:00", "end_time": "23:00", "worked_seconds": 999999,
    }])
    assert result.status_code == 200, result.data
    saved = result.data["report"]["items"][0]
    assert (saved["kind"], saved["start_time"], saved["end_time"], saved["worked_seconds"]) == ("phone", "09:15", "10:05", 3000)
    stored = DailyReportItem.objects.get(report_id=result.data["report"]["id"])
    assert stored.kind == "phone" and stored.time_source == "phone"
    with frozen(now):
        reloaded = client_for(user).get(url(shared, f"daily-reports/day/{D}/"))
    assert reloaded.data["report"]["items"][0] == saved
    result = put_day(shared, user, day=D, now=now, submit=True, revision=1, items=[{
        "kind": "phone", "text": saved["text"], "issue_id": str(issue.id),
    }])
    assert result.status_code == 200 and result.data["report"]["status"] == "submitted"
    from .test_ticket_eight import run
    period = {"type": "absolute", "from": str(D), "to": str(D)}
    summary = run(shared, user, "daily_reports", {"range": period, "columns": ["phone_count", "phone"], "filters": []}, now=now)
    assert summary["rows"][0]["cells"] == [1, saved["text"]]
    detail = run(shared, user, "daily_report_items", {
        "range": period, "columns": ["kind"], "filters": [{"field": "kind", "op": "eq", "value": "phone"}],
    }, now=now)
    assert detail["rows"][0]["cells"] == ["تماس تلفنی"]


@pytest.mark.parametrize("mode", ["missing_ticket", "ordinary_ticket", "wrong_day", "future_call"])
def test_phone_section_rejects_missing_or_unproven_call_times(shared, mode):
    user = shared["employee"]
    day, now = D, NOW
    issue, _ = phone_record(shared)
    identifier = str(issue.id)
    if mode == "missing_ticket":
        identifier = None
    elif mode == "ordinary_ticket":
        identifier = str(ticket(shared, user).id)
    elif mode == "wrong_day":
        day = D + timedelta(days=1)
        now = at(day, 11)
    else:
        now = at(D, 9, 30)
    result = put_day(shared, user, day=day, now=now, items=[{"kind": "phone", "text": "تماس", "issue_id": identifier}])
    assert result.status_code == 400


def test_old_phone_report_appears_in_phone_section_without_rewriting_history(shared):
    from types import SimpleNamespace
    assert daily_reports.item_kind(SimpleNamespace(kind="done", time_source="phone")) == "phone"
    assert daily_reports.item_kind(SimpleNamespace(kind="in_progress", time_source="timer")) == "in_progress"


@pytest.mark.parametrize("format_version", ["legacy_date", "legacy_timestamps", "current"])
def test_same_call_duration_in_table_suggestions_and_existing_report(shared, format_version):
    from plane.app.services.ticket_core import deadline_badges

    workspace, user = ws(shared), shared["employee"]
    issue, record = phone_record(shared)
    if format_version == "legacy_date":
        record.data["ticket_call_date"] = record.data.pop("ticket_phone_date")
    elif format_version == "legacy_timestamps":
        record.data = {
            "ticket_phone_started_at": at(D, 9, 15).isoformat(),
            "ticket_phone_ended_at": at(D, 10, 5).isoformat(),
        }
    record.save(update_fields=["data"])
    now = at(D + timedelta(days=2), 11)
    badge = deadline_badges([issue.id], workspace, now=now)[str(issue.id)]
    assert badge["work_clock"]["seconds"] == 3000
    assert not badge["work_clock"]["running"]
    suggestions = daily_report_draft.suggestions(workspace, user, D, now=now)
    call = next(row for row in suggestions if row["source_id"] == str(issue.id))
    assert (call["kind"], call["worked_seconds"]) == ("phone", 3000)
    result = put_day(shared, user, day=D, now=now, submit=False, items=[{
        "kind": "phone", "text": "پشتیبانی تلفنی", "issue_id": str(issue.id),
    }])
    assert result.status_code == 200, result.data
    report = result.data["report"]["id"]
    DailyReportItem.objects.filter(report_id=report).update(
        kind="done", time_source="recorded", start_time=None, end_time=None, worked_seconds=0,
    )
    with frozen(now):
        reloaded = client_for(user).get(url(shared, f"daily-reports/day/{D}/"))
    item = reloaded.data["report"]["items"][0]
    assert (item["kind"], item["start_time"], item["end_time"], item["worked_seconds"]) == ("phone", "09:15", "10:05", 3000)
    assert DailyReportItem.objects.get(report_id=report).start_time is None
