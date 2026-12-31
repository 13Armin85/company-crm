"""Daily reports describe real work and reuse saved telephone intervals."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.app.services import daily_report_draft as draft
from plane.app.services import ticket_core, ticket_work_sessions
from plane.db.models import (
    EntityRecord,
    EntityType,
    Issue,
    TicketWorkSession,
    WorkflowDecision,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowVersion,
)
from .test_ticket_eight import D, NOW, at, client_for, frozen, org, put_day, ticket, url, ws

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("legacy", [False, True])
def test_open_yesterday_timer_is_not_carried_into_today_without_today_activity(org, legacy):
    user, workspace = org["employee"], ws(org)
    yesterday = D - timedelta(days=1)
    with frozen(at(yesterday, 9)):
        issue = ticket(org, user, status="in_progress", name="کار دیروز بدون فعالیت امروز")
    if legacy:
        TicketWorkSession.objects.filter(issue=issue).delete(soft=False)
    assert ticket_work_sessions.day_seconds(workspace, user, D, now=NOW).get(issue.id, 0) > 0
    with frozen(NOW):
        client = client_for(user)
        today = client.get(url(org, f"daily-reports/day/{D}/draft/"))
        previous = client.get(url(org, f"daily-reports/day/{yesterday}/draft/"))
    assert today.status_code == 200 and today.data["suggestions"] == []
    assert str(issue.id) in {row["source_id"] for row in previous.data["suggestions"]}
    saved = put_day(org, user, day=yesterday, now=NOW, items=[{
        "kind": "in_progress", "text": "فعالیت روز گذشته", "issue_id": str(issue.id),
    }])
    assert saved.status_code == 200 and saved.data["date"] == yesterday.isoformat()
    assert not draft.suggestions(workspace, user, D, now=NOW, include_unmeasured=True)


def test_own_changes_and_session_boundaries_belong_only_to_selected_day(org):
    user, workspace = org["employee"], ws(org)
    with frozen(at(D - timedelta(days=2), 9)):
        issue = ticket(org, user, status="in_progress")
    with frozen(at(D, 10)):
        ticket_core.record(issue, user, "record.field_changed", field="name", after="اصلاح امروز")
    current = draft.suggestions(workspace, user, D, now=NOW, include_unmeasured=True)
    assert str(issue.id) in {row["source_id"] for row in current}
    tomorrow = D + timedelta(days=1)
    assert not draft.suggestions(workspace, user, tomorrow, now=at(tomorrow, 11), include_unmeasured=True)
    TicketWorkSession.objects.filter(issue=issue, user=user).update(ends_at=at(tomorrow, 10))
    assert str(issue.id) in {row["source_id"] for row in draft.suggestions(
        workspace, user, tomorrow, now=at(tomorrow, 11), include_unmeasured=True,
    )}


def test_same_day_status_change_is_suggested_without_inventing_work_or_carrying_it_forward(org):
    user, workspace = org["employee"], ws(org)
    with frozen(at(D - timedelta(days=1), 9)):
        issue = ticket(org, user, status="queued")
    with frozen(at(D, 10)):
        ticket_core.record(issue, user, "record.status_changed", field="status", after="در انتظار")
    rows = draft.suggestions(workspace, user, D, now=NOW, include_unmeasured=True)
    result = next(row for row in rows if row["source_id"] == str(issue.id))
    assert result["unmeasured"] and result["worked_seconds"] == 0
    assert not draft.suggestions(workspace, org["colleague"], D, now=NOW, include_unmeasured=True)
    assert not draft.suggestions(workspace, user, D + timedelta(days=1),
                                 now=at(D + timedelta(days=1), 11), include_unmeasured=True)


def test_another_person_edit_does_not_refresh_an_old_running_ticket_for_assignee(org):
    user, workspace = org["employee"], ws(org)
    with frozen(at(D - timedelta(days=1), 9)):
        issue = ticket(org, user, status="in_progress")
    with frozen(at(D, 10)):
        ticket_core.record(issue, org["colleague"], "record.field_changed", field="name", after="اصلاح همکار")
    assert not draft.suggestions(workspace, user, D, now=NOW, include_unmeasured=True)


def test_recorded_work_keeps_actual_day_when_entered_later(org):
    user, workspace = org["employee"], ws(org)
    yesterday = D - timedelta(days=1)
    with frozen(at(yesterday, 9)):
        issue = ticket(org, user, status="done")
    Issue.objects.filter(pk=issue.pk).update(recorded_work={"rows": [{
        "date": yesterday.isoformat(), "performer_id": str(user.id), "seconds": 1800,
    }]})
    with frozen(at(D, 10)):
        ticket_core.record(issue, user, "ticket.category_changed", category_after="done")
    assert not draft.suggestions(workspace, user, D, now=NOW, include_unmeasured=True)
    previous = draft.suggestions(workspace, user, yesterday, now=NOW, include_unmeasured=True)
    measured = next(row for row in previous if row["source_kind"] == "issue")
    assert measured["worked_seconds"] == 1800 and measured["time_source"] == "recorded"
    assert measured["at"][:10] == yesterday.isoformat()


def phone_record(org, user=None, **data):
    user = user or org["employee"]
    issue = ticket(org, user, name="راهنمایی تلفنی مشتری", status="done")
    entity = EntityType.objects.get(workspace=ws(org), code="ticket")
    subtype = EntityType.objects.get(workspace=ws(org), code="ticket-phone")
    record = EntityRecord.objects.get(entity=entity, source_id=issue.id)
    record.subtype = subtype
    record.data = {
        "ticket_phone_date": D.isoformat(),
        "ticket_phone_from": "09:15",
        "ticket_phone_to": "10:05",
        **data,
    }
    record.save(created_by_id=user.id)
    # The call was entered on a different day; its actual date remains authoritative.
    Issue.objects.filter(pk=issue.pk).update(created_at=at(D + timedelta(days=1), 8), updated_at=at(D, 10))
    return issue, record


def test_workflow_decisions_and_non_ticket_audit_are_never_report_suggestions(org):
    entity = EntityType.objects.get(workspace=ws(org), code="ticket")
    issue = ticket(org, org["employee"])
    definition = WorkflowDefinition.objects.create(workspace=ws(org), entity=entity, title="تصمیم داخلی")
    version = WorkflowVersion.objects.create(definition=definition, number=1, status="published")
    instance = WorkflowInstance.objects.create(
        workspace=ws(org),
        entity=entity,
        record_id=issue.id,
        definition=definition,
        version=version,
        current_step="end",
        status="completed",
    )
    with frozen(at(D, 9)):
        WorkflowDecision.objects.create(instance=instance, kind="transition", actor=org["employee"], version_number=1)
    with CaptureQueriesContext(connection) as queries:
        result = draft.suggestions(ws(org), org["employee"], D, now=NOW)
    assert not [row for row in result if row["kind"] != "created"]
    assert not any('FROM "crm_workflow_decisions"' in query["sql"] for query in queries)


def test_phone_without_customer_keeps_actual_date_and_interval_in_suggestion_and_saved_report(org):
    issue, _ = phone_record(org)
    rows = draft.suggestions(ws(org), org["employee"], D, now=NOW)
    call = next(row for row in rows if row["source_id"] == str(issue.id))
    assert call["starts_at"] == f"{D}T09:15:00+03:30"
    assert call["ends_at"] == f"{D}T10:05:00+03:30"
    assert "ثبت تیکت" not in call["text"] and "تغییر وضعیت" not in call["text"]
    response = put_day(
        org,
        org["employee"],
        submit=True,
        items=[
            {
                "kind": "done",
                "text": call["text"],
                "issue_id": str(issue.id),
                "source_kind": "issue",
                "source_id": str(issue.id),
            }
        ],
    )
    assert response.status_code == 200, response.data
    saved = response.data["report"]["items"][0]
    assert (saved["start_time"], saved["end_time"], saved["duration_minutes"]) == ("09:15", "10:05", 50)


def test_phone_times_do_not_replace_explicit_report_times_or_move_to_another_day(org):
    issue, _ = phone_record(org)
    response = put_day(
        org,
        org["employee"],
        items=[
            {
                "kind": "done",
                "text": "زمان اصلاح‌شده",
                "issue_id": str(issue.id),
                "start_time": "09:30",
                "end_time": "10:00",
            }
        ],
    )
    assert response.status_code == 200, response.data
    item = response.data["report"]["items"][0]
    assert (item["start_time"], item["end_time"]) == ("09:30", "10:00")
    assert not [row for row in draft.suggestions(ws(org), org["employee"], D + timedelta(days=1), now=at(D + timedelta(days=1), 11)) if row["kind"] != "created"]


def test_phone_suggestions_are_scoped_and_future_calls_are_not_completed_work(org):
    phone_record(org, user=org["outsider"])
    phone_record(org, ticket_phone_from="15:00", ticket_phone_to="16:00")
    assert draft.suggestions(ws(org), org["employee"], D, now=NOW) == []


def test_work_picker_exposes_phone_interval_without_extra_per_ticket_reads(org):
    from plane.app.services.daily_reports import work_options

    issue, _ = phone_record(org)
    row = next(row for row in work_options(ws(org), org["employee"], now=NOW)["tickets"] if row["id"] == str(issue.id))
    assert row["starts_at"].endswith("09:15:00+03:30")
    assert row["ends_at"].endswith("10:05:00+03:30")
    assert row["worked_seconds"] == 50 * 60 and row["time_source"] == "phone"
    later = at(D + timedelta(days=2), 11)
    historical = work_options(ws(org), org["employee"], now=later, day=D)["tickets"]
    assert next(item for item in historical if item["id"] == str(issue.id))["worked_seconds"] == 50 * 60
    earlier = work_options(ws(org), org["employee"], now=later, day=D-timedelta(days=1))["tickets"]
    assert str(issue.id) not in {item["id"] for item in earlier}
    outside, _ = phone_record(org, user=org["outsider"])
    visible = work_options(ws(org), org["employee"], now=later, day=D)["tickets"]
    assert str(outside.id) not in {item["id"] for item in visible}
