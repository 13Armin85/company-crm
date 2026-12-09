"""Account-owned dashboard state, reset recovery and concurrent device contracts."""

from copy import deepcopy
from uuid import UUID

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from plane.app.services.dashboard_layout import arrange_tabs
from plane.db.models import DashboardConfiguration, User, WorkspaceMember
from plane.tests.contract.app.test_entity_engine import engine
from plane.tests.contract.app.test_ticket_seven import dashboard_path

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_saved_layout_is_identical_on_another_device_and_isolated_per_account(engine):
    workspace, user, client = engine
    original = client.get(dashboard_path(workspace)).data
    tabs = deepcopy(original["tabs"])
    tabs[0]["title"] = "Account layout"
    tabs[0]["widgets"].reverse()
    tabs[0]["widgets"][0]["w"] = 12
    tabs[0]["widgets"][0]["x"] = 0
    result = client.put(dashboard_path(workspace), {"tabs": tabs, "revision": original["revision"]}, format="json")
    assert result.status_code == 200, result.data
    other_device = APIClient()
    other_device.force_authenticate(user)
    read = other_device.get(dashboard_path(workspace))
    assert read.data["tabs"] == result.data["tabs"]
    assert read.data["revision"] == result.data["revision"]
    assert result.data["tabs"] == arrange_tabs(tabs)
    other = User.objects.create(username="layout-other", email="layout-other@example.test")
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=20)
    other_device.force_authenticate(other)
    separate = other_device.get(dashboard_path(workspace))
    assert separate.status_code == 200, separate.data
    assert separate.data["tabs"][0]["title"] != "Account layout"
    assert client.get(dashboard_path(workspace)).data["tabs"] == result.data["tabs"]


def test_repeated_reset_updates_existing_row_and_rejects_stale_device_writes(engine):
    workspace, user, client = engine
    layout = client.get(dashboard_path(workspace)).data
    pk = DashboardConfiguration.objects.get(workspace=workspace, user=user).pk
    stale = deepcopy(layout)
    for _ in range(3):
        response = client.delete(dashboard_path(workspace), {"revision": layout["revision"]}, format="json")
        assert response.status_code == 200, response.data
        assert response.data["revision"] > layout["revision"]
        assert response.data["tabs"][0]["widgets"]
        layout = response.data
        row = DashboardConfiguration.objects.get(workspace=workspace, user=user)
        assert row.pk == pk
        assert row.deleted_at is None
        assert row.tabs == layout["tabs"]
    assert DashboardConfiguration.all_objects.filter(workspace=workspace, user=user).count() == 1
    assert client.put(dashboard_path(workspace), stale, format="json").status_code == 400
    assert client.delete(dashboard_path(workspace), {"revision": stale["revision"]}, format="json").status_code == 400
    assert client.get(dashboard_path(workspace)).data["tabs"] == layout["tabs"]


def test_legacy_reset_request_without_revision_is_compatible(engine):
    workspace, _, client = engine
    client.get(dashboard_path(workspace))
    assert client.delete(dashboard_path(workspace)).status_code == 200


def test_soft_deleted_configuration_is_recovered_without_unique_constraint_error(engine):
    workspace, user, client = engine
    row = DashboardConfiguration.objects.create(
        workspace=workspace, user=user, tabs=[], revision=7, deleted_at=timezone.now(),
    )
    response = client.get(dashboard_path(workspace))
    assert response.status_code == 200, response.data
    assert response.data["revision"] > 7
    row.refresh_from_db()
    assert row.deleted_at is None
    assert row.tabs == response.data["tabs"]
    assert DashboardConfiguration.all_objects.filter(workspace=workspace, user=user).count() == 1


def test_new_tabs_and_copied_widget_ids_are_created_and_persisted_by_server(engine):
    workspace, _, client = engine
    layout = client.get(dashboard_path(workspace)).data
    copied = client.post(dashboard_path(workspace, "tabs/"), {
        "tabs": layout["tabs"], "revision": layout["revision"], "copy_id": layout["tabs"][0]["id"],
    }, format="json")
    assert copied.status_code == 201, copied.data
    source, copy = layout["tabs"][0], copied.data["tabs"][-1]
    assert str(UUID(copy["id"])) == copied.data["tab_id"]
    assert source["id"] != copy["id"]
    assert len(source["widgets"]) == len(copy["widgets"])
    assert {widget["id"] for widget in source["widgets"]}.isdisjoint(widget["id"] for widget in copy["widgets"])
    assert client.get(dashboard_path(workspace)).data["tabs"] == copied.data["tabs"]
    created = client.post(dashboard_path(workspace, "tabs/"), {
        "tabs": copied.data["tabs"], "revision": copied.data["revision"], "title": "Server tab",
    }, format="json")
    assert created.status_code == 201, created.data
    assert created.data["tabs"][-1]["title"] == "Server tab"
    assert client.get(dashboard_path(workspace)).data["tabs"] == created.data["tabs"]


def test_copying_unshared_or_read_only_tab_is_forbidden(engine):
    workspace, _, client = engine
    layout = client.get(dashboard_path(workspace)).data
    other = User.objects.create(username="private-layout", email="private-layout@example.test")
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=20)
    DashboardConfiguration.objects.create(workspace=workspace, user=other, tabs=[{
        "id": "private-tab", "title": "Private", "widgets": [],
        "share": {"users": [], "mode": "read"},
    }])
    denied = client.post(dashboard_path(workspace, "tabs/"), {
        "tabs": layout["tabs"], "revision": layout["revision"], "copy_id": "private-tab", "owner": str(other.id),
    }, format="json")
    assert denied.status_code == 403
    assert client.get(dashboard_path(workspace)).data["tabs"] == layout["tabs"]


@pytest.mark.parametrize("revision", [True, "1", None, -1])
def test_invalid_revision_cannot_overwrite_saved_layout(engine, revision):
    workspace, _, client = engine
    layout = client.get(dashboard_path(workspace)).data
    response = client.put(dashboard_path(workspace), {"tabs": [], "revision": revision}, format="json")
    assert response.status_code == 400
    assert client.get(dashboard_path(workspace)).data["tabs"] == layout["tabs"]


def test_server_arrangement_is_stable_and_does_not_overlap_different_heights():
    tabs = [{"widgets": [
        {"w": 3, "h": 2}, {"w": 6, "h": 5}, {"w": 6, "h": 3}, {"w": 6, "h": 2}, {"w": 12, "h": 2},
    ]}]
    arranged = arrange_tabs(tabs)
    assert arranged == arrange_tabs(arranged)
    assert "x" not in tabs[0]["widgets"][0]
    assert [(w["x"], w["y"]) for w in arranged[0]["widgets"]] == [(0, 0), (3, 0), (0, 5), (6, 5), (0, 8)]
