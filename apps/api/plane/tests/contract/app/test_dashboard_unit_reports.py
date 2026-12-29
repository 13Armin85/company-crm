from datetime import date, datetime, time, timedelta, timezone

import pytest

from plane.app.services.access_control import get_effective_permissions
from plane.app.services.unit_reports import UNIT_REPORTS_PERMISSION
from plane.db.models import (
    DailyReport,
    DailyReportItem,
    OrganizationPermission,
    OrganizationRole,
    OrganizationUnit,
    Project,
    UserOrganizationRole,
    UserPermissionException,
    WorkEvent,
    WorkEventParticipant,
)

from .test_ticket_five import client_for, grant
from .test_ticket_five import org as org_fixture

org = org_fixture
pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def dashboard(org):
    return f"/api/workspaces/{org['workspace'].slug}/dashboard/"


@pytest.mark.parametrize("role", ["manager", "upper"])
def test_unit_managers_without_report_or_dashboard_grants_can_open_widget(org, role):
    manager = org[role]
    client = client_for(manager)
    permission = OrganizationPermission.objects.get(workspace=org["workspace"], code="Dashboard.Personal.Manage")
    UserPermissionException.objects.create(
        workspace=org["workspace"], user=manager, permission=permission, effect="DENY"
    )
    access = get_effective_permissions(manager, org["workspace"])["permissions"]
    assert UNIT_REPORTS_PERMISSION in access
    assert "DailyReport.Team.View" not in access
    assert "Dashboard.Personal.Manage" not in access
    page = client.get(dashboard(org))
    assert page.status_code == 200 and page.data["can_unit_reports"]
    assert page.data["can_manage_personal"] is False
    assert [item["type"] for item in page.data["gallery"]] == ["unit-reports"]
    assert [item["type"] for item in page.data["tabs"][0]["widgets"]] == ["unit-reports"]
    assert client.put(dashboard(org), {"tabs": [], "revision": 0}, format="json").status_code == 403
    reports = client.get(dashboard(org) + "daily-reports/")
    assert reports.status_code == 200
    found = {row["person"]["id"] for row in reports.data["results"]}
    assert str(org["employee"].id) in found
    assert (str(org["manager"].id) in found) == (role == "upper")
    assert str(org["outsider"].id) not in found


@pytest.mark.parametrize("role", ["admin", "manager", "upper"])
def test_reports_widget_is_an_editable_personal_card_and_removal_survives_reload(org, role):
    viewer = org[role]
    client = client_for(viewer)
    path = dashboard(org)
    layout = client.get(path).data
    assert "unit-reports" in {item["type"] for item in layout["gallery"]}
    tab = layout["tabs"][0]
    report = next(w for w in tab["widgets"] if w["type"] == "unit-reports")
    assert not report.get("locked")
    assert report["config"] == {}
    tab["widgets"].remove(report)
    result = client.put(path, {"tabs": layout["tabs"], "revision": layout["revision"]}, format="json")
    assert result.status_code == 200, result.data
    refreshed = client.get(path).data
    assert all(w["type"] != "unit-reports" for t in refreshed["tabs"] for w in t["widgets"])
    assert refreshed["revision"] == result.data["revision"]
    payload = {"type": "unit-reports", "tab_id": tab["id"], "revision": refreshed["revision"], "tabs": refreshed["tabs"]}
    added = client.post(path + "widgets/", payload, format="json")
    assert added.status_code == 201, added.data
    assert client.post(path + "widgets/", payload, format="json").status_code == 400
    widgets = added.data["tabs"][0]["widgets"]
    card = widgets.pop()
    assert card["id"] == added.data["widget_id"] and card["type"] == "unit-reports"
    card.update(w=6, h=5, x=0, y=0, title="گزارش اعضای تیم")
    widgets.insert(0, card)
    saved = client.put(path, {"tabs": added.data["tabs"], "revision": added.data["revision"]}, format="json")
    assert saved.status_code == 200, saved.data
    assert client.get(path).data["tabs"][0]["widgets"][0] == card


def test_limited_manager_can_remove_and_restore_only_the_report_card(org):
    viewer, workspace = org["manager"], org["workspace"]
    client = client_for(viewer)
    path = dashboard(org)
    original = client.get(path).data["tabs"]
    permission = OrganizationPermission.objects.get(workspace=workspace, code="Dashboard.Personal.Manage")
    denial = UserPermissionException.objects.create(workspace=workspace, user=viewer, permission=permission, effect="DENY")
    limited = client.get(path).data
    payload = {"tabs": limited["tabs"], "revision": limited["revision"]}
    assert client.post(path + "widgets/", {**payload, "type": "note"}, format="json").status_code == 403
    payload["tabs"][0]["widgets"] = []
    saved = client.put(path, payload, format="json")
    assert saved.status_code == 200
    assert client.get(path).data["tabs"][0]["widgets"] == []
    added = client.post(path + "widgets/", {**saved.data, "type": "unit-reports"}, format="json")
    assert added.status_code == 201, added.data
    assert [w["type"] for w in added.data["tabs"][0]["widgets"]] == ["unit-reports"]
    confirmed = client.put(path, added.data, format="json")
    assert confirmed.status_code == 200 and confirmed.data["revision"] == added.data["revision"]
    denial.is_active = False
    denial.save(update_fields=["is_active"])
    restored = client.get(path).data["tabs"]
    assert [w for t in restored for w in t["widgets"] if w["type"] != "unit-reports"] == [
        w for t in original for w in t["widgets"] if w["type"] != "unit-reports"
    ]


def test_gallery_and_layout_writes_reject_unauthorized_report_widgets(org):
    client = client_for(org["employee"])
    path = dashboard(org)
    layout = client.get(path).data
    assert "unit-reports" not in {item["type"] for item in layout["gallery"]}
    data = {"tabs": layout["tabs"], "revision": layout["revision"]}
    assert client.post(path + "widgets/", {**data, "type": "unit-reports"}, format="json").status_code == 403
    data["tabs"][0]["widgets"].append({"id": "injected", "type": "unit-reports"})
    assert client.put(path, data, format="json").status_code == 403


def test_employee_cannot_use_list_or_detail(org):
    viewer = org["employee"]
    client = client_for(viewer)
    assert UNIT_REPORTS_PERMISSION not in get_effective_permissions(viewer, org["workspace"])["permissions"]
    path = dashboard(org) + "daily-reports/"
    assert client.get(path).status_code == 403
    assert client.get(path + f"{org['colleague'].id}/").status_code == 403


@pytest.mark.parametrize("role_name", ["مدیر مالی", "مدیر‌واحد", "مدیر"])
def test_manager_role_without_direct_unit_gets_widget_and_respects_existing_report_grants(org, role_name):
    workspace, viewer = org["workspace"], org["outsider"]
    role, _ = OrganizationRole.objects.get_or_create(workspace=workspace, name=role_name)
    assignment = UserOrganizationRole.objects.create(workspace=workspace, role=role, user=viewer)
    client = client_for(viewer)
    path = dashboard(org) + "daily-reports/"
    assert UNIT_REPORTS_PERMISSION in get_effective_permissions(viewer, workspace)["permissions"]
    assert client.get(dashboard(org)).data["can_unit_reports"]
    if role.system_key != "admin":
        assert client.get(path).data["count"] == 0
        assert client.get(path + f"{org['employee'].id}/").status_code == 404
        grant(viewer, "Report.ViewAll")
    response = client.get(path)
    assert response.status_code == 200 and response.data["count"] > 0
    assert str(viewer.id) not in {row["person"]["id"] for row in response.data["results"]}
    assert client.get(path + f"{org['employee'].id}/").status_code == 200
    assignment.is_active = False
    assignment.save(update_fields=["is_active"])
    assert client.get(path).status_code == 403


def test_active_system_admin_role_is_independent_of_label_and_unit(org):
    workspace, viewer = org["workspace"], org["admin"]
    admin = OrganizationRole.objects.get(workspace=workspace, system_key="admin")
    admin.name = "مدیریت سامانه"
    admin.save(update_fields=["name"])
    client = client_for(viewer)
    assert UNIT_REPORTS_PERMISSION in get_effective_permissions(viewer, workspace)["permissions"]
    assert client.get(dashboard(org)).data["can_unit_reports"]
    assert client.get(dashboard(org) + "daily-reports/").data["count"] > 0


@pytest.mark.parametrize("name", ["دستیار مدیر", "مدیریت اسناد", "کارمند"])
def test_non_manager_role_with_all_reports_cannot_open_manager_widget(org, name):
    workspace, viewer = org["workspace"], org["outsider"]
    grant(viewer, "Report.ViewAll")
    role = OrganizationRole.objects.create(workspace=workspace, name=name)
    UserOrganizationRole.objects.create(workspace=workspace, role=role, user=viewer)
    assert client_for(viewer).get(dashboard(org) + "daily-reports/").status_code == 403


def test_moving_unit_management_revokes_access_and_empty_units_still_show_widget(org):
    unit = OrganizationUnit.objects.create(workspace=org["workspace"], title="Empty unit", manager=org["outsider"])
    path = dashboard(org) + "daily-reports/"
    client = client_for(org["outsider"])
    result = client.get(path)
    assert result.status_code == 200 and result.data["count"] == 0
    unit.is_active = False
    unit.save(update_fields=["is_active"])
    assert client.get(path).status_code == 403


def test_date_changes_report_and_detail_protects_outside_units_projects_and_events(org):
    workspace, employee = org["workspace"], org["employee"]
    monday = date(2026, 11, 16)
    tuesday = monday + timedelta(days=1)
    submitted = DailyReport.objects.create(workspace=workspace, user=employee, work_date=monday, status="submitted")
    draft = DailyReport.objects.create(workspace=workspace, user=employee, work_date=tuesday)
    DailyReportItem.objects.create(report=submitted, kind="done", text="Monday work", worked_seconds=5405)
    DailyReportItem.objects.create(
        report=draft, kind="phone", text="Tuesday call", time_source="phone", start_time=time(10), end_time=time(11)
    )
    project = Project.objects.create(workspace=workspace, name="Unrelated project", identifier="CLOSED")
    DailyReportItem.objects.create(report=draft, kind="done", text="Hidden project detail", project=project)
    private = WorkEvent.objects.create(
        workspace=workspace,
        kind=WorkEvent.Kind.MEETING,
        title="Private meeting",
        starts_at=datetime.combine(tuesday, time(10), timezone.utc),
        ends_at=datetime.combine(tuesday, time(11), timezone.utc),
        created_by=employee,
    )
    WorkEventParticipant.objects.create(event=private, user=employee)
    DailyReportItem.objects.create(
        report=draft, kind="done", text="Hidden event detail", source_kind="event", source_id=str(private.id)
    )
    client = client_for(org["manager"])
    endpoint = dashboard(org) + "daily-reports/"
    summary = client.get(endpoint, {"date": monday.isoformat()})
    assert summary.data["summary"]["submitted"] == 1
    path = endpoint + f"{employee.id}/"
    first = client.get(path, {"date": monday.isoformat()})
    assert first.status_code == 200 and first.data["report"]["items"][0]["worked_seconds"] == 5405
    second = client.get(path, {"date": tuesday.isoformat()})
    assert second.status_code == 200 and second.data["can"]["edit"] is False
    assert second.data["report"]["status"] == "draft"
    assert second.data["report"]["restricted_item_count"] == 2
    assert [(item["text"], item["start_time"], item["end_time"]) for item in second.data["report"]["items"]] == [
        ("Tuesday call", "10:00", "11:00")
    ]
    assert client.get(endpoint + f"{org['outsider'].id}/").status_code == 404
    assert client.get(endpoint, {"date": "invalid"}).status_code == 400


def test_widget_distinguishes_empty_submissions_from_restricted_reports(org):
    workspace, employee = org["workspace"], org["employee"]
    day = date(2026, 11, 16)
    report = DailyReport.objects.create(workspace=workspace, user=employee, work_date=day, status="submitted")
    client = client_for(org["manager"])
    path = dashboard(org) + "daily-reports/"
    params = {"date": day.isoformat()}

    summary = client.get(path, params).data
    assert summary["summary"]["submitted"] == 0
    assert not next(row for row in summary["results"] if row["person"]["id"] == str(employee.id))["has_report"]
    assert client.get(path + f"{employee.id}/", params).data["report"]["status"] == "draft"

    project = Project.objects.create(workspace=workspace, name="Restricted project", identifier="PRIVATE")
    DailyReportItem.objects.create(report=report, kind="done", text="Restricted work", project=project)
    assert client.get(path, params).data["summary"]["submitted"] == 1
    detail = client.get(path + f"{employee.id}/", params).data["report"]
    assert detail["status"] == "submitted" and detail["restricted_item_count"] == 1 and not detail["items"]
