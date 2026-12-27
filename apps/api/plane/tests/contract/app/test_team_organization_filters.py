import pytest

from plane.db.models import OrganizationUnit, OrganizationUnitMember, Issue, WorkspaceMember
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture(autouse=True)
def programmer_roles(org):
    from plane.db.models import OrganizationRole, UserOrganizationRole
    role = OrganizationRole.objects.create(workspace=org["workspace"], name="برنامه نویس شهرسازی")
    for key in ["employee", "colleague", "delegate", "manager"]:
        UserOrganizationRole.objects.create(workspace=org["workspace"], user=org[key], role=role)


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


def test_roster_and_role_choices_only_include_active_chart_people(org):
    client = client_for(org["admin"])
    url = f"/api/workspaces/{org['workspace'].slug}/dashboard/team/"
    response = client.get(url)
    ids = {card["id"] for card in response.data["cards"]}
    assert str(org["employee"].id) in ids and str(org["manager"].id) in ids
    assert str(org["outsider"].id) not in ids
    assert all(card["unit_ids"] for card in response.data["cards"])
    assert not any(role["name"] == "role-outsider" for role in response.data["filters"]["roles"])
    assert client.get(url + f"members/{org['outsider'].id}/").status_code == 404
    relation = OrganizationUnitMember.objects.get(unit=org["team"], user=org["employee"])
    relation.is_active = False
    relation.save(update_fields=["is_active"])
    response = client.get(url)
    assert str(org["employee"].id) in {card["id"] for card in response.data["cards"]}
    from plane.db.models import UserOrganizationRole
    UserOrganizationRole.objects.filter(user=org["employee"], role__name="برنامه نویس شهرسازی").update(is_active=False)
    response = client.get(url)
    assert str(org["employee"].id) not in {card["id"] for card in response.data["cards"]}
    assert not any(role["name"] == "role-employee" for role in response.data["filters"]["roles"])
    relation.is_active = True
    relation.save(update_fields=["is_active"])
    UserOrganizationRole.objects.filter(user=org["employee"], role__name="برنامه نویس شهرسازی").update(is_active=True)
    assert str(org["employee"].id) in {card["id"] for card in client.get(url).data["cards"]}


def test_disabled_units_do_not_hide_programmers_but_inactive_workspace_people_have_no_cards(org):
    OrganizationUnit.objects.filter(pk=org["team"].pk).update(is_active=False)
    url = f"/api/workspaces/{org['workspace'].slug}/dashboard/team/"
    response = client_for(org["admin"]).get(url)
    assert str(org["employee"].id) in {card["id"] for card in response.data["cards"]}
    assert str(org["manager"].id) in {card["id"] for card in response.data["cards"]}
    OrganizationUnit.objects.filter(pk=org["team"].pk).update(is_active=True)
    WorkspaceMember.objects.filter(workspace=org["workspace"], member=org["employee"]).update(is_active=False)
    response = client_for(org["admin"]).get(url)
    assert str(org["employee"].id) not in {card["id"] for card in response.data["cards"]}


def test_project_scope_does_not_add_people_outside_chart(org):
    from plane.db.models import Project, ProjectMember

    project = Project.objects.create(workspace=org["workspace"], name="Scoped chart", identifier="CHART")
    for user in (org["employee"], org["outsider"]):
        ProjectMember.objects.create(workspace=org["workspace"], project=project, member=user)
    ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org["admin"], role=20)
    response = client_for(org["admin"]).get(
        f"/api/workspaces/{org['workspace'].slug}/dashboard/team/", {"project": str(project.id)}
    )
    assert response.status_code == 200, response.data
    assert [card["id"] for card in response.data["cards"]] == [str(org["employee"].id)]


def test_empty_chart_skips_workload_aggregation(org):
    from unittest.mock import patch
    from plane.app.services.dashboard_team import idle_company_cards

    OrganizationUnit.objects.filter(workspace=org["workspace"]).update(is_active=False)
    with patch("plane.app.services.dashboard_team.company_workload") as counts:
        assert idle_company_cards(org["workspace"]) == []
    counts.assert_not_called()
