"""Daily reports describe real work and reuse saved telephone intervals."""

from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.app.services import daily_report_draft as draft
from plane.db.models import (
    EntityRecord,
    EntityType,
    Issue,
    WorkflowDecision,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowVersion,
)
from .test_ticket_eight import D, NOW, at, frozen, org, put_day, ticket, ws

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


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
