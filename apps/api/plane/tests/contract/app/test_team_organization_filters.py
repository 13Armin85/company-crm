import pytest

from plane.db.models import OrganizationUnit, OrganizationUnitMember, Issue
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_filters_follow_chart_even_when_unit_has_no_idle_cards(org):
    empty = OrganizationUnit.objects.create(workspace=org["workspace"], title="Empty team", parent=org["department"])
    busy = ticket(org, org["employee"], status="in_progress")
    url = f"/api/workspaces/{org['workspace'].slug}/dashboard/team/"
    first = client_for(org["admin"]).get(url)
    assert first.status_code == 200
    units = {row["id"]: row for row in first.data["filters"]["units"]}
    assert str(empty.id) in units
    assert units[str(empty.id)]["parent_id"] == str(org["department"].id)
    assert org["department"].title in units[str(empty.id)]["name"]
    Issue.objects.filter(pk=busy.pk).update(status="done")
    second = client_for(org["admin"]).get(url, {"search": "no matching member"})
    assert second.data["filters"] == first.data["filters"]


def test_secondary_membership_manager_and_descendants_are_respected(org):
    extra = OrganizationUnit.objects.create(workspace=org["workspace"], title="Second team", parent=org["department"])
    OrganizationUnitMember.objects.create(unit=extra, user=org["employee"])
    client = client_for(org["admin"])
    url = f"/api/workspaces/{org['workspace'].slug}/dashboard/team/"
    for unit in (org["team"], extra):
        response = client.get(url, {"unit": str(unit.id)})
        assert str(org["employee"].id) in {row["id"] for row in response.data["cards"]}
    direct = client.get(url, {"unit": str(org["department"].id)})
    assert str(org["employee"].id) not in {row["id"] for row in direct.data["cards"]}
    children = client.get(url, {"unit": str(org["department"].id), "descendants": "true"})
    assert str(org["employee"].id) in {row["id"] for row in children.data["cards"]}
    manager = client.get(url, {"unit": str(org["team"].id)})
    assert str(org["manager"].id) in {row["id"] for row in manager.data["cards"]}
    card = next(row for row in children.data["cards"] if row["id"] == str(org["employee"].id))
    assert len(card["unit_ids"]) == 2 and card["unit_depth"] == 1
