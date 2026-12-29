from datetime import time, timedelta

import pytest

from plane.app.services import report_sources, ticket_core, workflow_engine
from plane.app.services.daily_report_draft import suggestions
from plane.app.services.ticket_work_sessions import day_seconds
from plane.db.models import EntityEvent, Issue, UserAbsence, WorkSchedule, WorkScheduleDay

from .test_ticket_eight import D, at, client_for, frozen, get_day, org, revoke, ticket, url, ws
from .test_workflow_engine import act, create_workflow, move, start, step

pytestmark = [pytest.mark.django_db, pytest.mark.contract]

NEXT = D + timedelta(days=1)
RECORDED = D + timedelta(days=2)


def period(day, start_at, end_at, **values):
    return {"date": day.isoformat(), "from": start_at, "to": end_at, **values}


def completion(org, issue, user, action, rows, **values):
    with frozen(at(RECORDED, 16)):
        return client_for(user).post(
            url(org, f"tickets/{issue.id}/completion/"),
            {"action": action, "rows": rows, **values},
            format="json",
        )


def test_record_correct_and_report_work_by_actual_date(org):
    workspace, actor = ws(org), org["employee"]
    schedule = WorkSchedule.objects.create(workspace=workspace, scope="person", user=actor, effective_from=D)
    for day in (D, NEXT, RECORDED):
        WorkScheduleDay.objects.create(
            schedule=schedule, weekday=day.weekday(), start_time=time(8), end_time=time(16),
            breaks=[{"start": "12:00", "end": "13:00"}],
        )
    with frozen(at(RECORDED, 9)):
        issue = ticket(org, actor, target_minutes=16 * 60, status="in_progress")
    original_created = issue.created_at
    rows = [period(NEXT, "12:00", "16:00"), period(D, "08:00", "10:00", note="رفع اشکال")]
    preview = completion(org, issue, actor, "preview", rows)
    assert preview.status_code == 200, preview.data
    assert preview.data["late"]
    assert [row["seconds"] for row in preview.data["rows"]] == [7200, 10800]
    assert preview.data["seconds"] == 18000
    assert preview.data["deductions"]["0"]["break"] == 3600
    assert completion(org, issue, actor, "record", rows).status_code == 400
    saved = completion(org, issue, actor, "record", rows, late_reason="کار فوری بود")
    assert saved.status_code == 200, saved.data
    issue.refresh_from_db()
    assert issue.status == "done"
    assert issue.created_at == original_created
    assert issue.target_started_at == at(D, 8)
    assert not ticket_core.is_overdue(issue, at(RECORDED, 16))
    clock = ticket_core.deadline_payload(issue, actor, now=at(RECORDED, 16))
    assert clock["clock"]["seconds"] == 18000 and not clock["clock"]["running"]
    assert day_seconds(workspace, actor, D, now=at(RECORDED, 16)) == {issue.id: 7200}
    assert day_seconds(workspace, actor, NEXT, now=at(RECORDED, 16)) == {issue.id: 10800}
    assert not day_seconds(workspace, actor, RECORDED, now=at(RECORDED, 16))
    assert any(row["worked_seconds"] == 7200 for row in suggestions(workspace, actor, D, now=at(RECORDED, 16)))
    assert EntityEvent.objects.filter(record_id=issue.pk, event_type="ticket.work_segment").count() == 2
    assert completion(org, issue, actor, "record", rows, late_reason="تکرار").status_code == 403
    old_revision = issue.revision
    rows[1] = period(D, "08:00", "09:00")
    changed = completion(org, issue, actor, "correct", rows, revision=old_revision, late_reason="کار فوری بود", reason="اصلاح ساعت")
    assert changed.status_code == 200, changed.data
    assert day_seconds(workspace, actor, D, now=at(RECORDED, 16)) == {issue.id: 3600}
    report = get_day(org, actor, D, now=at(RECORDED, 16))
    assert report.data["recorded_work"][0]["seconds"] == 3600
    audit = EntityEvent.objects.get(record_id=issue.pk, event_type="ticket.work_corrected")
    assert audit.before["seconds"] == 18000 and audit.after["seconds"] == 14400
    output = report_sources.run(
        workspace, actor, "my_work",
        {"columns": ["recording_type", "work_minutes"], "filters": [{"field": "recording_type", "op": "eq", "value": "after_work"}]},
    )
    assert output["rows"][0]["cells"] == ["ثبت پس‌از انجام", 240]
    Issue.objects.filter(pk=issue.pk).update(status="closed")
    assert completion(org, issue, actor, "correct", rows, late_reason="کار فوری بود", reason="تغییر").status_code == 403


@pytest.mark.parametrize(("rows", "message"), [
    ([period(RECORDED + timedelta(days=1), "08:00", "09:00")], "آینده"),
    ([period(RECORDED, "15:00", "17:00")], "فعلی"),
    ([period(D, "10:00", "09:00")], "بعد از"),
    ([period(D, "08:00", "10:00"), period(D, "09:00", "11:00")], "هم‌پوشانی"),
    ([period(D, "00:00", "01:00")], "غیرکاری"),
])
def test_api_invalid_periods_are_rejected_without_writes(org, rows, message):
    actor = org["employee"]
    issue = ticket(org, actor)
    response = completion(org, issue, actor, "record", rows, late_reason="توضیح")
    assert response.status_code == 400, response.data
    assert all(message in str(error) for error in response.data["rows"].values())
    issue.refresh_from_db()
    assert not issue.recorded_work and issue.status == "todo"
    assert not EntityEvent.objects.filter(record_id=issue.pk, event_type="ticket.work_segment").exists()


def test_api_rejects_another_users_ticket_and_previews_approved_leave(org):
    actor, other = org["employee"], org["colleague"]
    issue = ticket(org, actor)
    rows = [period(D, "08:00", "11:00", performer_id=str(other.id))]
    UserAbsence.objects.create(
        workspace=ws(org), user=other, starts_at=at(D, 9), ends_at=at(D, 10),
        status=UserAbsence.Status.SCHEDULED, reason="مرخصی",
    )
    response = completion(org, issue, actor, "preview", rows)
    assert response.status_code == 200, response.data
    assert response.data["rows"][0]["seconds"] == 7200
    assert response.data["deductions"]["0"]["absence"] == 3600
    revoke(other, "Issue.Status.Edit")
    denied = completion(org, issue, other, "record", rows, late_reason="توضیح")
    assert denied.status_code in {403, 404}, denied.data
    assert not EntityEvent.objects.filter(record_id=issue.pk, event_type="ticket.work_recorded").exists()


def workflow_graph():
    return {
        "steps": [
            step("open", "باز", "start", "todo"),
            step("done", "انجام شده", status="done", ordered_exits=True, field_actions=[
                {"field": "title", "phase": "enter", "mode": "constant", "value": "برای تست"},
            ]),
            step("testing", "تست", status="testing", entry_condition={"field": "title", "op": "starts_with", "value": "برای"}),
            step("closed", "بسته", "end", "closed", {"type": "none"}),
        ],
        "transitions": [
            move("complete", "open", "done"),
            move("test", "done", "testing", auto=True, condition={"field": "title", "op": "eq", "value": "برای تست"}),
            move("default", "done", "closed", default=True),
            move("close", "testing", "closed", "end"),
        ],
    }


def test_completion_holds_at_done_and_executes_entry_actions(org):
    actor, workspace = org["employee"], ws(org)
    definition, version = create_workflow(org["admin"], workspace, workflow_graph())
    issue = ticket(org, actor, name="نام اولیه")
    instance = start(workspace, issue, actor, now=at(RECORDED, 8))
    rows = [period(D, "08:00", "10:00")]
    saved = completion(org, issue, actor, "record", rows, late_reason="ثبت با تأخیر")
    assert saved.status_code == 200, saved.data
    issue.refresh_from_db()
    instance.refresh_from_db()
    assert issue.status == "done" and issue.name == "برای تست" and instance.current_step == "done"
    audit = EntityEvent.objects.get(record_id=issue.pk, event_type="workflow.field_changed")
    assert audit.before == "نام اولیه" and audit.after == "برای تست"
    path = workflow_engine.simulate(definition, version.graph, {"title": "نمونه"}, subject=actor, creator=actor)
    assert [stage["step"] for stage in path] == ["open", "done", "testing", "closed"]
    assert path[1]["field_changes"][0]["after"] == "برای تست"
    issue.refresh_from_db()
    assert issue.status == "done"


def test_entry_rule_rejects_a_transition_with_the_current_field_value(org):
    actor, workspace = org["employee"], ws(org)
    graph = workflow_graph()
    graph["steps"][1]["entry_condition"] = {"field": "title", "op": "eq", "value": "عنوان لازم"}
    create_workflow(org["admin"], workspace, graph)
    issue = ticket(org, actor, name="عنوان واقعی")
    instance = start(workspace, issue, actor)
    result = act(actor, instance, "transition", workspace, transition="complete")
    assert result.status_code == 400, result.data
    assert "عنوان واقعی" in str(result.data) and "عنوان لازم" in str(result.data)
    issue.refresh_from_db()
    assert issue.status == "todo" and issue.name == "عنوان واقعی"


def test_conditional_actions_are_ordered_and_change_target_and_content(org):
    workspace, actor = ws(org), org["employee"]
    graph = workflow_graph()
    graph["steps"][1]["field_actions"] = [
        {"field": "workflow_target_minutes", "phase": "enter", "mode": "constant", "value": 120,
         "condition": {"field": "title", "op": "starts_with", "value": "فوری"}},
        {"field": "workflow_target_minutes", "phase": "enter", "mode": "add", "value": 30,
         "condition": {"field": "workflow_target_minutes", "op": "between", "value": [100, 140]}},
        {"field": "title", "phase": "enter", "mode": "constant", "value": "موقت"},
        {"field": "title", "phase": "enter", "mode": "constant", "value": "برای تست"},
        {"field": "title", "phase": "exit", "mode": "constant", "value": "برای تست نهایی"},
    ]
    create_workflow(org["admin"], workspace, graph)
    for title, target in [("فوری، بررسی", 150), ("عادی", None)]:
        issue = ticket(org, actor, name=title)
        instance = start(workspace, issue, actor, now=at(RECORDED, 8))
        result = completion(org, issue, actor, "record", [period(D, "08:00", "09:00")], late_reason="اتمام قبلی")
        assert result.status_code == 200, result.data
        issue.refresh_from_db()
        assert issue.target_minutes == target and issue.name == "برای تست"
        assert EntityEvent.objects.filter(record_id=issue.pk, event_type="workflow.field_changed", field="title").count() == 2
        response = act(actor, instance, "transition", workspace, transition="test")
        assert response.status_code == 200, response.data
        issue.refresh_from_db()
        assert issue.name == "برای تست نهایی" and issue.status == "testing"


def test_two_sample_tickets_choose_different_exits_without_writes(org):
    from .test_workflow_engine import url as workflow_url

    workspace, actor = ws(org), org["employee"]
    graph = workflow_graph()
    graph["steps"][1]["field_actions"] = []
    graph["steps"][2].pop("entry_condition")
    graph["transitions"][1]["condition"] = {"field": "title", "op": "eq", "value": "نیازمند تست"}
    _, version = create_workflow(org["admin"], workspace, graph)
    for title, destination in [("نیازمند تست", "testing"), ("تأیید تست", "closed")]:
        sample = ticket(org, actor, name=title)
        response = client_for(org["admin"]).post(
            workflow_url(workspace, f"versions/{version.id}/simulate/"),
            {"ticket": str(sample.id), "subject": str(actor.id), "from_step": "done"}, format="json"
        )
        assert response.status_code == 200, response.data
        assert response.data["path"][1]["step"] == destination
        sample.refresh_from_db()
        assert sample.status == "todo" and sample.name == title


def test_cycle_and_system_writes_are_rejected_at_publish(org):
    workspace = ws(org)
    graph = workflow_graph()
    definition, version = create_workflow(org["admin"], workspace, graph, publish=False)
    graph["steps"][1]["field_actions"][0]["field"] = "__record_creator"
    graph["transitions"].append(move("again", "testing", "done", auto=True))
    issues = workflow_engine.validate_graph(definition, graph)
    assert any("مقداردهی" in item["message"] for item in issues)
    assert any("چرخه" in item["message"] for item in issues)


def test_type_lookup_and_entry_date_use_the_native_ticket(org):
    from plane.db.models import IssueType

    workspace, actor = ws(org), org["employee"]
    kind = IssueType.objects.create(workspace=workspace, name="نوع آزمون گردش‌کار")
    graph = workflow_graph()
    graph["steps"][1]["field_actions"].append(
        {"field": "workflow_ticket_type", "phase": "enter", "mode": "constant", "value": str(kind.pk)}
    )
    graph["steps"][2]["entry_condition"] = {"field": "workflow_ticket_type", "op": "eq", "value": str(kind.id)}
    create_workflow(org["admin"], workspace, graph)
    issue = ticket(org, actor)
    instance = start(workspace, issue, actor, now=at(RECORDED, 8))
    result = completion(org, issue, actor, "record", [period(D, "08:00", "09:00")], late_reason="کار قبلی")
    assert result.status_code == 200, result.data
    issue.refresh_from_db()
    assert issue.type_id == kind.pk
    assert act(actor, instance, "transition", workspace, transition="test").status_code == 200
    issue.refresh_from_db()
    assert issue.status == "testing"
