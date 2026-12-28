"""Core dashboard access, persistence, widget isolation and team providers."""

import pytest
from django.test import override_settings

from plane.db.models import DashboardConfiguration, OrganizationUnit, OrganizationUnitMember, User, WorkspaceMember
from plane.app.services.dashboard_team import team_cards
from plane.app.services.entity_identifiers import format_record_number
from plane.tests.contract.app.test_entity_engine import engine, make_entity, create_record

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def dashboard_path(workspace, suffix=""):
    return f"/api/workspaces/{workspace.slug}/dashboard/{suffix}"


def test_new_personal_dashboard_has_live_server_widgets(engine):
    workspace, _, client = engine
    response = client.get(dashboard_path(workspace))

    assert response.status_code == 200, response.data
    widgets = response.data["tabs"][0]["widgets"]
    assert [widget["type"] for widget in widgets] == ["counter", "my-work", "table", "chart", "calendar", "unit-reports"]
    # Unit reports have their own permission-scoped endpoint.
    for widget in widgets[:-1]:
        result = client.post(dashboard_path(workspace, "widgets/data/"), {"widget": widget}, format="json")
        assert result.status_code == 200, (widget["type"], result.data)
        assert not result.data.get("hidden"), widget["type"]


def test_existing_empty_personal_dashboard_is_backfilled_once(engine):
    workspace, user, client = engine
    legacy_tabs = [
        {"id": "legacy-home", "title": "کارهای من", "widgets": []},
        {
            "id": "legacy-team",
            "title": "تیم من",
            "widgets": [
                {
                    "id": "legacy-team-widget",
                    "type": "team-cards",
                    "x": 0,
                    "y": 0,
                    "w": 12,
                    "h": 5,
                    "config": {"entity": "ticket"},
                }
            ],
        },
    ]
    DashboardConfiguration.objects.create(workspace=workspace, user=user, tabs=legacy_tabs)

    first = client.get(dashboard_path(workspace))
    assert first.status_code == 200, first.data
    assert [widget["type"] for widget in first.data["tabs"][0]["widgets"]] == [
        "counter", "my-work", "table", "chart", "calendar", "unit-reports"
    ]
    assert first.data["tabs"][1] == legacy_tabs[1]
    assert first.data["revision"] > 1

    second = client.get(dashboard_path(workspace))
    assert second.data["tabs"] == first.data["tabs"]
    assert second.data["revision"] == first.data["revision"]


def test_customized_empty_dashboard_is_not_backfilled(engine):
    workspace, user, client = engine
    tabs = [{"id": "custom", "title": "کارهای من", "widgets": [], "unit_reports_initialized": True}]
    DashboardConfiguration.objects.create(workspace=workspace, user=user, tabs=tabs, revision=2)

    response = client.get(dashboard_path(workspace))
    assert response.status_code == 200, response.data
    assert response.data["tabs"] == tabs
    assert response.data["revision"] == 2


def test_new_work_identifier_uses_tt_prefix_without_separator(engine):
    workspace, _, _ = engine
    from plane.db.models import EntityType

    entity = EntityType.objects.get(workspace=workspace, code="ticket", parent__isnull=True)
    assert format_record_number(entity, 4569) == "TT4569"
    entity.numbering = {"prefix": "TT", "padding": 6}
    assert format_record_number(entity, 1921) == "TT001921"


def test_personal_dashboard_and_widget_query_share_entity_layer(engine):
    workspace, _, client = engine
    entity, _ = make_entity(engine)
    create_record(engine, entity, {"title": "اول"})
    opened = client.get(dashboard_path(workspace))
    assert opened.status_code == 200, opened.data
    tab = opened.data["tabs"][0]
    tab["widgets"] = [
        {
            "id": "counter-1",
            "type": "counter",
            "title": "شمار",
            "x": 0,
            "y": 0,
            "w": 6,
            "h": 3,
            "config": {"entity": "sample"},
        }
    ]
    saved = client.put(dashboard_path(workspace), {"tabs": [tab], "revision": opened.data["revision"]}, format="json")
    assert saved.status_code == 200, saved.data
    assert client.get(dashboard_path(workspace)).data["tabs"][0]["widgets"][0]["id"] == "counter-1"
    count = client.post(dashboard_path(workspace, "widgets/data/"), {"widget": tab["widgets"][0]}, format="json")
    assert count.status_code == 200, count.data
    assert count.data["value"] == 1
    filtered = client.post(
        dashboard_path(workspace, "widgets/data/"),
        {
            "widget": {
                "type": "counter",
                "config": {"entity": "sample", "filter": {"field": "title", "op": "contains", "value": "اول"}},
            }
        },
        format="json",
    )
    assert filtered.status_code == 200, filtered.data
    assert filtered.data["value"] == 1
    invalid = client.post(
        dashboard_path(workspace, "widgets/data/"),
        {"widget": {"type": "counter", "config": {"entity": "missing"}}},
        format="json",
    )
    assert invalid.status_code == 400
    assert (
        client.post(dashboard_path(workspace, "widgets/data/"), {"widget": tab["widgets"][0]}, format="json").data[
            "value"
        ]
        == 1
    )


def test_activity_widget_identifies_actor_record_and_field(engine):
    from plane.app.services.entity_records import emit

    workspace, actor, client = engine
    entity, _ = make_entity(engine)
    record = create_record(engine, entity, {"title": "پیگیری فاکتور"})
    emit(entity, actor, "record.field_changed", record["id"], "title", "پیش‌نویس", "پیگیری فاکتور")

    response = client.post(
        dashboard_path(workspace, "widgets/data/"),
        {"widget": {"type": "activity", "config": {"entity": "sample"}}},
        format="json",
    )

    assert response.status_code == 200, response.data
    changed = next(item for item in response.data["items"] if item["event"] == "record.field_changed")
    assert changed["record"] == "پیگیری فاکتور"
    assert changed["actor"] == actor.display_name
    assert changed["field"] == "عنوان"
    assert changed["before"] == "پیش‌نویس"
    assert changed["after"] == "پیگیری فاکتور"
    assert all(item["event"] != "record.updated" for item in response.data["items"])


def test_adding_widget_persists_immediately_in_backend(engine):
    workspace, _, client = engine
    opened = client.get(dashboard_path(workspace)).data
    tab = opened["tabs"][0]
    previous_count = len(tab["widgets"])

    response = client.post(
        dashboard_path(workspace, "widgets/"),
        {
            "type": "note",
            "tab_id": tab["id"],
            "tabs": opened["tabs"],
            "revision": opened["revision"],
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    assert len(response.data["tabs"][0]["widgets"]) == previous_count + 1
    assert response.data["tabs"][0]["widgets"][-1]["id"] == response.data["widget_id"]
    assert response.data["tabs"][0]["widgets"][-1]["type"] == "note"
    assert client.get(dashboard_path(workspace)).data["tabs"] == response.data["tabs"]

    stale = client.post(
        dashboard_path(workspace, "widgets/"),
        {
            "type": "note",
            "tab_id": tab["id"],
            "tabs": opened["tabs"],
            "revision": opened["revision"],
        },
        format="json",
    )
    assert stale.status_code == 400
    assert len(client.get(dashboard_path(workspace)).data["tabs"][0]["widgets"]) == previous_count + 1


def test_adding_role_widget_creates_missing_tab_in_backend(engine):
    from plane.app.services.dashboard_layout import selected_role

    workspace, user, client = engine
    role = selected_role(workspace, user)
    assert role is not None
    response = client.post(
        dashboard_path(workspace, f"defaults/{role.id}/widgets/"),
        {
            "type": "counter",
            "tabs": [],
            "revision": 0,
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    assert len(response.data["tabs"]) == 1
    assert response.data["tabs"][0]["widgets"][0]["type"] == "counter"
    saved = client.get(dashboard_path(workspace, f"defaults/{role.id}/"))
    assert saved.data["tabs"] == response.data["tabs"]


def test_role_dashboard_without_saved_layout_has_usable_starter(engine):
    from plane.app.services.dashboard_layout import selected_role

    workspace, user, client = engine
    role = selected_role(workspace, user)
    response = client.get(dashboard_path(workspace, f"defaults/{role.id}/"))
    assert response.status_code == 200, response.data
    assert response.data["revision"] == 0
    assert response.data["tabs"][0]["widgets"]
    saved = client.put(
        dashboard_path(workspace, f"defaults/{role.id}/"),
        {
            "tabs": response.data["tabs"],
            "revision": 0,
        },
        format="json",
    )
    assert saved.status_code == 200, saved.data
    assert client.get(dashboard_path(workspace, f"defaults/{role.id}/")).data["tabs"] == saved.data["tabs"]


def test_ticket_table_widget_returns_project_and_assignee_names(engine):
    from plane.db.models import EntityType

    workspace, actor, client = engine
    project = create_record(
        engine, EntityType.objects.get(workspace=workspace, code="project"), {"title": "پروژه نمایشی"}
    )
    ticket = create_record(
        engine,
        EntityType.objects.get(workspace=workspace, code="ticket"),
        {
            "title": "کار نمایشی",
            "project": project["id"],
            "ticket_assignees": [str(actor.id)],
        },
    )
    widget = {"type": "table", "config": {"entity": "ticket", "columns": ["title", "project", "ticket_assignees"]}}
    response = client.post(dashboard_path(workspace, "widgets/data/"), {"widget": widget}, format="json")
    assert response.status_code == 200, response.data
    row = next(item for item in response.data["results"] if item["id"] == ticket["id"])
    assert row["values"]["project"] == project["id"]
    assert row["values"]["ticket_assignees"] == [str(actor.id)]
    assert row["display_values"]["project"] == "پروژه نمایشی"
    assert row["display_values"]["ticket_assignees"] == actor.display_name


def test_ticket_table_widget_returns_persian_status_labels(engine):
    workspace, actor, client = engine
    tasks_url = dashboard_path(workspace).replace("dashboard/", "tasks/")
    created = client.post(
        tasks_url,
        {
            "name": "کار در جریان",
            "status": "in_progress",
            "assignee_id": str(actor.id),
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    widget = {"type": "table", "config": {"entity": "ticket", "columns": ["title", "ticket_state"]}}
    response = client.post(dashboard_path(workspace, "widgets/data/"), {"widget": widget}, format="json")

    assert response.status_code == 200, response.data
    row = next(item for item in response.data["results"] if item["title"] == "کار در جریان")
    assert row["values"]["ticket_state"] == "in_progress"
    assert row["display_values"]["ticket_state"] == "در حال انجام"


def test_ticket_table_widget_resolves_project_state_id_to_persian_name(engine):
    from plane.db.models import EntityType, State

    workspace, _, client = engine
    project_entity = EntityType.objects.get(workspace=workspace, code="project")
    ticket_entity = EntityType.objects.get(workspace=workspace, code="ticket")
    project = create_record(engine, project_entity, {"title": "پروژه وضعیت"})
    state = State.objects.get(workspace=workspace, project_id=project["id"], name="در حال انجام")
    ticket = create_record(
        engine,
        ticket_entity,
        {
            "title": "کار دارای وضعیت پروژه",
            "project": project["id"],
            "ticket_state": str(state.id),
        },
    )
    widget = {"type": "table", "config": {"entity": "ticket", "columns": ["title", "ticket_state"]}}
    response = client.post(dashboard_path(workspace, "widgets/data/"), {"widget": widget}, format="json")

    assert response.status_code == 200, response.data
    row = next(item for item in response.data["results"] if item["id"] == ticket["id"])
    assert row["values"]["ticket_state"] == str(state.id)
    assert row["display_values"]["ticket_state"] == "در حال انجام"
    options = client.get(
        f"/api/workspaces/{workspace.slug}/engine/entities/ticket/options/ticket_state/",
        {"parent": project["id"]},
    )
    assert options.status_code == 200, options.data
    assert next(item for item in options.data["results"] if item["id"] == str(state.id))["title"] == "در حال انجام"


def test_calendar_widget_uses_jalali_month_boundaries(engine):
    workspace, _, client = engine
    entity, _ = make_entity(engine, [{"code": "due_on", "title": "موعد", "kind": "date", "config": {}}])
    for day in ("2024-03-19", "2024-03-20", "2024-04-19", "2024-04-20"):
        create_record(engine, entity, {"title": day, "due_on": day})
    widget = {
        "type": "calendar",
        "config": {
            "entity": "sample",
            "date_field": "due_on",
            "calendar_view": "month",
            "calendar_range": {"start": "2024-03-20", "end": "2024-04-20"},
        },
    }
    response = client.post(dashboard_path(workspace, "widgets/data/"), {"widget": widget}, format="json")
    assert response.status_code == 200, response.data
    assert [item["date"] for item in response.data["items"]] == ["2024-03-20", "2024-04-19"]
    assert [item["title"] for item in response.data["items"]] == ["2024-03-20", "2024-04-19"]
    widget["config"]["calendar_range"]["end"] = "2024-04-21"
    invalid = client.post(dashboard_path(workspace, "widgets/data/"), {"widget": widget}, format="json")
    assert invalid.status_code == 400


def test_my_work_widget_uses_assignee_and_open_state(engine):
    workspace, user, client = engine
    tasks_url = dashboard_path(workspace).replace("dashboard/", "tasks/")
    owned = client.post(
        tasks_url, {"name": "کار مسئول", "assignee_id": str(user.id), "status": "review"}, format="json"
    )
    assert owned.status_code == 201, owned.data
    closed = client.post(tasks_url, {"name": "کار بسته", "assignee_id": str(user.id), "status": "done"}, format="json")
    assert closed.status_code == 201, closed.data
    removed = client.post(tasks_url, {"name": "کار حذف‌شده", "assignee_id": str(user.id)}, format="json")
    assert removed.status_code == 201, removed.data
    assert client.delete(f"{tasks_url}{removed.data['id']}/").status_code == 204
    widget = {"type": "my-work", "config": {"entity": "ticket", "rows": 8}}
    response = client.post(dashboard_path(workspace, "widgets/data/"), {"widget": widget}, format="json")
    assert response.status_code == 200, response.data
    assert [row["title"] for row in response.data["results"]] == ["کار مسئول"]
    approvals = client.post(
        dashboard_path(workspace, "widgets/data/"),
        {"widget": {"type": "approvals", "config": {"entity": "ticket"}}},
        format="json",
    )
    assert approvals.status_code == 200, approvals.data
    assert [row["title"] for row in approvals.data["results"]] == ["کار مسئول"]


def test_locked_role_widget_cannot_be_removed(engine):
    workspace, user, client = engine
    from plane.app.services.dashboard_layout import selected_role

    role = selected_role(workspace, user)
    assert role is not None
    tab = {
        "id": "role-home",
        "title": "پیش‌فرض",
        "widgets": [
            {
                "id": "locked-1",
                "type": "note",
                "locked": True,
                "x": 0,
                "y": 0,
                "w": 6,
                "h": 2,
                "config": {"text": "مهم"},
            }
        ],
    }
    response = client.put(
        dashboard_path(workspace, f"defaults/{role.id}/"), {"tabs": [tab], "revision": 0}, format="json"
    )
    assert response.status_code == 200, response.data
    gallery = client.get(dashboard_path(workspace, f"defaults/{role.id}/"))
    assert gallery.status_code == 200
    assert {"note", "unit-reports"} <= {item["type"] for item in gallery.data["gallery"]}
    personal = client.get(dashboard_path(workspace)).data
    assert next(item for item in personal["tabs"] if item["id"] == "role-home")["widgets"][0]["locked"]
    forbidden = client.put(
        dashboard_path(workspace),
        {"tabs": [{"id": "role-home", "title": "پیش‌فرض", "widgets": []}], "revision": personal["revision"]},
        format="json",
    )
    assert forbidden.status_code == 400


def test_team_endpoint_requires_permission_in_backend(engine):
    from rest_framework.test import APIClient

    workspace, _, _ = engine
    other = User.objects.create(username="dashboard-no-team", email="dashboard-no-team@example.test")
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=5)
    client = APIClient()
    client.force_authenticate(user=other)
    response = client.get(dashboard_path(workspace, "team/"))
    assert response.status_code == 403, response.data
    personal = client.get(dashboard_path(workspace))
    assert personal.status_code == 200, personal.data
    assert personal.data["can_team"] is False


def programmer_member(workspace, user):
    from plane.db.models import OrganizationRole, UserOrganizationRole

    role, _ = OrganizationRole.objects.get_or_create(
        workspace=workspace,
        name="\u0628\u0631\u0646\u0627\u0645\u0647 \u0646\u0648\u06cc\u0633 \u0645\u0627\u0644\u06cc",
    )
    UserOrganizationRole.objects.get_or_create(workspace=workspace, user=user, role=role)


class FakePresence:
    def status(self, workspace, user_ids, now):
        return {
            user_id: {"present": False, "label": "آزمایشی", "reason": "آزمایش", "return_at": now.isoformat()}
            for user_id in user_ids
        }


@override_settings(DASHBOARD_PRESENCE_PROVIDER="plane.tests.contract.app.test_ticket_seven.FakePresence")
def test_team_presence_provider_can_be_replaced_without_card_changes(engine):
    workspace, manager, client = engine
    other = User.objects.create(
        username="dashboard-team", email="dashboard-team@example.test", first_name="Team", last_name="Member"
    )
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=5)
    unit = OrganizationUnit.objects.create(workspace=workspace, title="تیم آزمایش", manager=manager)
    OrganizationUnitMember.objects.create(unit=unit, user=other)
    programmer_member(workspace, other)
    response = client.get(dashboard_path(workspace, "team/"))
    assert response.status_code == 200, response.data
    assert response.data["cards"][0]["presence"] == "absent"
    assert response.data["cards"][0]["color"] == "gray"


def test_team_started_review_red_transition_and_absence(engine):
    from datetime import timedelta
    from django.utils import timezone
    from plane.db.models import UserAbsence

    workspace, manager, client = engine
    active = User.objects.create(
        username="dashboard-active", email="dashboard-active@example.test", first_name="Active"
    )
    absent = User.objects.create(
        username="dashboard-absent", email="dashboard-absent@example.test", first_name="Absent"
    )
    for user in (active, absent):
        WorkspaceMember.objects.create(workspace=workspace, member=user, role=5)
    unit = OrganizationUnit.objects.create(workspace=workspace, title="تیم رنگ", manager=manager)
    for user in (active, absent):
        OrganizationUnitMember.objects.create(unit=unit, user=user)
        programmer_member(workspace, user)
    work = client.post(
        dashboard_path(workspace).replace("dashboard/", "tasks/"),
        {"name": "بررسی", "assignee_id": str(active.id), "status": "in_progress"},
        format="json",
    )
    assert work.status_code == 201, work.data
    UserAbsence.objects.create(
        workspace=workspace,
        user=absent,
        starts_at=timezone.now() - timedelta(hours=1),
        ends_at=timezone.now() + timedelta(days=1),
        reason="مرخصی",
    )
    cards = client.get(dashboard_path(workspace, "team/"))
    assert cards.status_code == 200, cards.data
    by_id = {card["id"]: card for card in cards.data["cards"]}
    assert by_id[str(active.id)]["color"] == "green"
    assert by_id[str(absent.id)]["color"] == "gray"
    assert by_id[str(absent.id)]["reason"] == "مرخصی"
    from plane.db.models import Issue

    issue = Issue.objects.get(id=work.data["id"])
    issue.status = "done"
    issue.save(update_fields=["status"])
    refreshed = client.get(dashboard_path(workspace, "team/"))
    assert next(card for card in refreshed.data["cards"] if card["id"] == str(active.id))["color"] == "red"


def test_dashboard_reads_do_not_send_idle_notifications_even_during_working_hours(engine):
    from datetime import datetime
    from unittest.mock import patch
    from zoneinfo import ZoneInfo
    from plane.app.views.workspace.dashboard import _issue_idle_alerts
    from plane.app.services.dashboard_team import settings_for
    from plane.db.models import Notification

    workspace, manager, _ = engine
    subordinate = User.objects.create(username="dashboard-idle", email="dashboard-idle@example.test")
    result = {
        "cards": [
            {
                "id": str(subordinate.id),
                "name": "عضو",
                "unit_path": "مدیریت / واحد تولید",
                "presence": "present",
                "in_progress_count": 0,
                "last_activity": None,
            }
        ]
    }
    zone = ZoneInfo("Asia/Tehran")
    with patch(
        "plane.app.views.workspace.dashboard.timezone.now", return_value=datetime(2026, 10, 26, 7, 59, tzinfo=zone)
    ):
        _issue_idle_alerts(workspace, manager, result)
    assert not Notification.objects.filter(workspace=workspace, entity_name="team_idle").exists()
    with patch(
        "plane.app.views.workspace.dashboard.timezone.now", return_value=datetime(2026, 10, 26, 8, 31, tzinfo=zone)
    ):
        _issue_idle_alerts(workspace, manager, result)
    assert Notification.objects.filter(workspace=workspace, entity_name="team_idle").count() == 0
    result["cards"][0]["unit_path"] = "مدیریت / واحد فروش"
    with patch(
        "plane.app.views.workspace.dashboard.timezone.now", return_value=datetime(2026, 10, 26, 9, 31, tzinfo=zone)
    ):
        _issue_idle_alerts(workspace, manager, result)
    assert Notification.objects.filter(workspace=workspace, entity_name="team_idle").count() == 0
    settings = settings_for(workspace, manager)
    settings.alert_enabled = False
    settings.save(update_fields=["alert_enabled"])
    with patch(
        "plane.app.views.workspace.dashboard.timezone.now", return_value=datetime(2026, 10, 26, 9, 31, tzinfo=zone)
    ):
        _issue_idle_alerts(workspace, manager, result)
    assert Notification.objects.filter(workspace=workspace, entity_name="team_idle").count() == 0
