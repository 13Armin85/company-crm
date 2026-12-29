from datetime import datetime
from importlib import import_module
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.apps import apps
from django.db import connection

from plane.app.services.dashboard_team import idle_company_cards, send_daily_idle_summary
from plane.utils.work_statuses import WORK_STATUSES, STATUS_CATEGORIES
from plane.app.services import ticket_core as core
from plane.db.models import EntityType, Issue, IssueAssignee, LookupValue, Notification, Project, State
from .test_ticket_five import org, ticket, client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_exact_status_catalog_and_terminal_categories(org):
    options = core.status_payload(ticket(org, org["employee"]), org["employee"])["options"]
    assert [option["title"] for option in options] == [title for _, title, _ in WORK_STATUSES]
    assert len(options) == 16
    assert "initial_review" in {option["id"] for option in options}
    assert [option["id"] for option in options][5:8] == ["done", "merged", "testing"]
    for code, category in STATUS_CATEGORIES.items():
        item = ticket(org, org["employee"], status=code)
        assert core.category_of(item) == category
        assert bool(item.completed_at) == (category == "done")


def test_self_referral_and_creation_are_allowed(org):
    user, workspace = org["employee"], org["workspace"]
    item = ticket(org, user)
    decision = core.refer(workspace, user, item.id, {"user_id": str(user.id)})
    assert decision.referred_by_id == decision.assigned_user_id == user.id
    assert IssueAssignee.objects.filter(issue=item, assignee=user).exists()
    from plane.app.services.task_policy import validate_other_assignees, validate_creation_assignees
    validate_other_assignees(user, workspace, [user.id])
    validate_creation_assignees(user, workspace.slug, {"assignee_ids": [str(user.id)]})
    response = client_for(user).post(
        f"/api/workspaces/{workspace.slug}/engine/entities/ticket/records/",
        {"subtype": "ticket-other", "values": {"title": "Self created ticket", "ticket_assignees": [str(user.id)]}},
        format="json",
    )
    assert response.status_code == 201, response.data
    assert IssueAssignee.objects.filter(issue_id=response.data["id"], assignee=user).exists()
    admin = client_for(org["admin"])
    form_url = f"/api/workspaces/{workspace.slug}/engine/forms/ticket/"
    for columns in (2, 3):
        form = admin.get(form_url).data
        draft = form["draft"]
        for section in draft["sections"]:
            section["columns"] = columns
        saved = admin.put(form_url, {"revision": form["revision"], "draft": draft}, format="json")
        assert saved.status_code == 200, saved.data
        published = admin.post(form_url, {"revision": saved.data["revision"], "change_note": "columns"}, format="json")
        assert published.status_code == 200, published.data
        summary = admin.get(f'/api/workspaces/{workspace.slug}/engine/entities/ticket/records/{response.data["id"]}/summary/')
        assert summary.status_code == 200 and summary.data["columns"] == columns, summary.data


def test_idle_company_cards_exclude_admins_and_anyone_with_started_work(org):
    busy = ticket(org, org["employee"], status="in_progress")
    ticket(org, org["colleague"], status="closed")
    grant(org["manager"], "Role.Permission.Assign")
    cards = idle_company_cards(org["workspace"])
    ids = {card["id"] for card in cards}
    assert str(org["employee"].id) not in ids
    assert str(org["admin"].id) not in ids
    assert str(org["manager"].id) not in ids
    assert str(org["colleague"].id) in ids
    assert str(org["outsider"].id) in ids  # No department membership is required.
    assert all(card["open_count"] == 0 and not card["active_tasks"] for card in cards)


def test_daily_idle_summary_goes_only_to_admins_once_at_eight(org):
    grant(org["manager"], "Role.Permission.Assign")
    ticket(org, org["employee"], status="in_progress")
    workspace = org["workspace"]
    zone = ZoneInfo("Asia/Tehran")
    assert send_daily_idle_summary(workspace, now=datetime(2026, 12, 2, 7, 59, tzinfo=zone)) == 0
    assert send_daily_idle_summary(workspace, now=datetime(2026, 12, 2, 8, 0, tzinfo=zone)) == 2
    assert send_daily_idle_summary(workspace, now=datetime(2026, 12, 2, 8, 0, tzinfo=zone)) == 0
    notices = Notification.objects.filter(workspace=workspace, sender="crm:daily-idle-summary")
    assert set(notices.values_list("receiver_id", flat=True)) == {org["admin"].id, org["manager"].id}
    for notice in notices:
        ids = {row["id"] for row in notice.data["users"]}
        assert not ids.intersection({str(org[key].id) for key in ("employee", "admin", "manager")})
        assert str(org["outsider"].id) in ids


def test_status_migration_preserves_existing_ticket_and_state_identity(org):
    workspace = org["workspace"]
    project = Project.objects.create(workspace=workspace, name="Migration", identifier="MIG")
    old = State.objects.create(workspace=workspace, project=project, name="In Progress", group="started")
    item = ticket(org, org["employee"], project=project, state=old)
    migration = import_module("plane.db.migrations.0182_standard_work_statuses")
    migration.standardize(apps, SimpleNamespace(connection=connection))
    migration.standardize(apps, SimpleNamespace(connection=connection))
    semantics = import_module("plane.db.migrations.0202_ticket_revision_and_state_semantics")
    semantics.backfill(apps, SimpleNamespace(connection=connection))
    merged = import_module("plane.db.migrations.0203_merged_status_and_empty_reports")
    merged.add_merged_status(apps, SimpleNamespace(connection=connection))
    revision = import_module("plane.db.migrations.0204_ticket_labels_and_phone_date")
    revision.update_catalog(apps, SimpleNamespace(connection=connection))
    revision.update_catalog(apps, SimpleNamespace(connection=connection))
    item.refresh_from_db()
    old.refresh_from_db()
    assert item.state_id == old.id and old.name == "در حال انجام"
    titles = list(State.objects.filter(project=project).order_by("sequence").values_list("name", flat=True))
    assert sorted(titles) == sorted(title for _, title, _ in WORK_STATUSES)
    assert titles.index("بررسی اولیه") == titles.index("در انتظار تحلیل") + 1
    assert LookupValue.objects.filter(category__workspace=workspace, category__code="task-status", is_active=True).count() == len(WORK_STATUSES)


def test_history_has_creation_actor_repeated_referrals_and_readable_status_names(org):
    user, workspace = org["employee"], org["workspace"]
    item = ticket(org, user)
    core.record(item, user, "record.field_changed", field="task_status", before="todo", after="in_progress")
    core.refer(workspace, user, item.id, {"user_id": str(user.id)})
    core.refer(workspace, user, item.id, {"user_id": str(user.id)})
    history = core.history(item)
    created = [row for row in history if row["type"] == "record.created"]
    assert len(created) == 1 and created[0]["actor"]
    assert len([row for row in history if row["type"] == "ticket.referred"]) == 2
    changed = next(row for row in history if row["type"] == "record.field_changed")
    assert changed["before_label"] == "باز" and changed["after_label"] == "در حال انجام"


def test_all_status_filters_match_project_and_standalone_work(org):
    from plane.db.models import ProjectMember
    workspace, user = org["workspace"], org["employee"]
    grant(user, "Issue.ViewAll", "Issue.ViewUnprojected")
    project = Project.objects.create(workspace=workspace, name="Status filters", identifier="FLT")
    ProjectMember.objects.create(workspace=workspace, project=project, member=user, role=15)
    ProjectMember.objects.create(workspace=workspace, project=project, member=org["colleague"], role=15)
    expected = {}
    for code, title, group in WORK_STATUSES:
        state = State.objects.create(workspace=workspace, project=project, name=title, group=group)
        standalone = ticket(org, user, status=code, name=f"filter-{code}")
        # Two in-progress cards for the same recipient would automatically queue the first.
        project_item = ticket(org, org["colleague"], creator=user, project=project, state=state, name=f"filter-{code}")
        expected[code] = {str(standalone.id), str(project_item.id)}
    client = client_for(user)
    for code in expected:
        response = client.get(f"/api/workspaces/{workspace.slug}/tasks/table/", {"view": "all", "tabs": "unified", "statuses": code})
        assert response.status_code == 200, response.data
        assert {str(row["item"]["id"]) for row in response.data["results"]} == expected[code], code
