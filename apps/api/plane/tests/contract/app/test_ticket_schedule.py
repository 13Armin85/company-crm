from datetime import date
from types import SimpleNamespace

import pytest

from plane.app.services import ticket_core as core
from plane.app.services.entity_records import default_value
from plane.app.serializers.issue import IssueCreateSerializer
from plane.db.models import EntityRecord, FieldDefinition, Project, ProjectMember
from .test_ticket_five import org, ticket, client_for, refer_url, at, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_date_range_and_day_count_share_native_creation_deadline(org):
    issue = ticket(org, org["employee"], target_minutes=120)
    grant(org["employee"], "Ticket.TargetSet")
    row = EntityRecord.objects.get(source_id=issue.id)
    revision = row.revision
    client = client_for(org["employee"])
    result = client.post(refer_url(org, issue, "target/"), {
        "start_date": "2026-12-10", "due_date": "2026-12-12", "days": 3, "reason": "بازهٔ انجام",
    }, format="json")
    assert result.status_code == 200, result.data
    assert (result.data["start_date"], result.data["due_date"], result.data["duration_days"]) == ("2026-12-10", "2026-12-12", 3)
    issue.refresh_from_db()
    row.refresh_from_db()
    assert (issue.start_date, issue.target_date) == (date(2026, 12, 10), date(2026, 12, 12))
    assert issue.target_started_at is None and issue.target_minutes == 120
    assert row.revision > revision
    path = f'/api/workspaces/{org["workspace"].slug}/engine/entities/ticket/records/{issue.id}/'
    record = client_for(org["admin"]).get(path)
    assert record.status_code == 200
    assert record.data["values"]["due_date"] == "2026-12-12"
    changed = client_for(org["admin"]).patch(path, {
        "revision": record.data["revision"], "values": {"due_date": "2026-12-14"},
    }, format="json")
    assert changed.status_code == 403, changed.data
    changed = client.post(refer_url(org, issue, "target/"), {
        "due_date": "2026-12-14", "reason": "تغییر از باکس مهلت انجام",
    }, format="json")
    assert changed.status_code == 200, changed.data
    fresh = client.get(refer_url(org, issue, "core/"))
    assert fresh.status_code == 200
    assert fresh.data["deadline"]["due_date"] == "2026-12-14"
    assert fresh.data["deadline"]["duration_days"] == 5
    reread = client_for(org["admin"]).get(path)
    invalid = client_for(org["admin"]).patch(path, {
        "revision": reread.data["revision"], "values": {"due_date": "2026-12-09"},
    }, format="json")
    assert invalid.status_code == 403
    issue.refresh_from_db()
    assert issue.target_date == date(2026, 12, 14)


def test_days_can_determine_end_and_invalid_intervals_roll_back(org):
    issue = ticket(org, org["employee"])
    grant(org["employee"], "Ticket.TargetSet")
    client = client_for(org["employee"])
    url = refer_url(org, issue, "target/")
    ok = client.post(url, {"start_date": "2026-12-30", "days": 3, "reason": "برنامه"}, format="json")
    assert ok.status_code == 200, ok.data
    assert ok.data["due_date"] == "2027-01-01"
    for data in (
        {"start_date": "2026-12-30", "due_date": "2026-12-29"},
        {"start_date": "2026-12-30", "due_date": "2026-12-31", "days": 3},
        {"start_date": "2026-12-30", "days": 0},
        {"start_date": "2026-12-30", "days": True},
    ):
        response = client.post(url, {**data, "reason": "خطا"}, format="json")
        assert response.status_code == 400, response.data
        issue.refresh_from_db()
        assert issue.target_date == date(2027, 1, 1)


def test_referral_cannot_bypass_the_dedicated_deadline_box(org):
    issue = ticket(org, org["employee"])
    response = client_for(org["employee"]).post(refer_url(org, issue), {
        "user_id": str(org["manager"].id), "start_date": "2026-12-20", "due_date": "2026-12-22", "days": 3,
    }, format="json")
    assert response.status_code == 400, response.data
    issue.refresh_from_db()
    assert core.schedule_payload(issue)["duration_days"] is None
    assert issue.target_date is None
    assert issue.target_started_at is None


def test_recipient_defaults_follow_the_saved_field_configuration(org):
    user = org["employee"]
    entity = SimpleNamespace(adapter="ticket")
    for source in (None, "assignee_ids", "assignee_id"):
        field = {"kind": "user", "code": "assignee", "binding": {"source": source},
                 "config": {"default_dynamic": "current_user", "default": str(user.id)}}
        assert default_value(field, user, entity) == str(user.id)
        field["config"]["multiple"] = True
        assert default_value(field, user, entity) == [str(user.id)]
        field["config"] = {"multiple": True}
        assert default_value(field, user, entity) is None
    assert default_value({"kind": "user", "code": "owner", "config": {"default_dynamic": "current_user"}}, user) == str(user.id)


def test_creation_schema_exposes_explicitly_configured_recipient_defaults(org):
    field = FieldDefinition.objects.get(workspace=org["workspace"], code="ticket_assignees")
    field.config = {**field.config, "default_dynamic": "current_user", "default": [str(org["admin"].id)]}
    field.save()
    result = client_for(org["admin"]).get(f'/api/workspaces/{org["workspace"].slug}/engine/entities/ticket/schema/')
    assert result.status_code == 200, result.data
    assert result.data["defaults"]["ticket_assignees"] == [str(org["admin"].id)]
    recipient = next(field for field in result.data["fields"] if field["code"] == "ticket_assignees")
    assert recipient["config"]["default"] == [str(org["admin"].id)]
    assert recipient["config"]["default_dynamic"] == "current_user"


def test_project_default_cannot_silently_assign_a_new_ticket(org):
    project = Project.objects.create(workspace=org["workspace"], name="پروژه", identifier="NOAUTO", default_assignee=org["colleague"])
    ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org["colleague"], role=15)
    serializer = IssueCreateSerializer(data={"name": "بدون گیرنده پیش‌فرض", "assignee_ids": []}, context={
        "project_id": project.id, "workspace_id": org["workspace"].id,
        "default_assignee_id": org["colleague"].id, "actor_id": org["admin"].id,
    })
    assert serializer.is_valid(), serializer.errors
    issue = serializer.save()
    assert not issue.issue_assignee.exists()


def test_scheduled_deadline_is_consistent_in_detail_badges_and_overdue_filter(org):
    issue = ticket(org, org["employee"], start_date=date(2026, 12, 1), target_date=date(2026, 12, 2))
    last_day = at(date(2026, 12, 2), 23, 59)
    expired = at(date(2026, 12, 3), 0)
    payload = core.deadline_payload(issue, org["employee"], now=last_day)
    assert payload["state"] == "near_due"
    assert payload["target_at"].startswith("2026-12-02T23:59:59")
    assert not core.is_overdue(issue, last_day)
    assert core.is_overdue(issue, expired)
    assert core.deadline_badges([issue.id], org["workspace"], expired)[str(issue.id)]["state"] == "overdue"
    assert issue.__class__.objects.filter(id=issue.id).filter(core.overdue_q(expired)).exists()
