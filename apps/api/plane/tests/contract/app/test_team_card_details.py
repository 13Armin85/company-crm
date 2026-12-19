import pytest
from plane.db.models import User, WorkspaceMember
from .test_ticket_five import org, ticket, grant, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture(autouse=True)
def programmer_roles(org):
    from plane.db.models import OrganizationRole, UserOrganizationRole
    role = OrganizationRole.objects.create(workspace=org["workspace"], name="برنامه نویس شهرسازی")
    for key in ["employee", "colleague", "delegate"]:
        UserOrganizationRole.objects.create(workspace=org["workspace"], user=org[key], role=role)


def path(org, suffix=""):
    return f"/api/workspaces/{org['workspace'].slug}/dashboard/team/{suffix}"


@pytest.mark.parametrize("viewer", ["employee", "admin"])
def test_visible_chart_cards_have_details_within_existing_viewer_scope(org, viewer):
    user = org[viewer]
    grant(org["employee"], "Dashboard.Team.View")
    client = client_for(user)
    response = client.get(path(org))
    assert response.status_code == 200, response.data
    assert str(org["outsider"].id) not in {card["id"] for card in response.data["cards"]}
    if viewer == "admin":
        assert str(org["employee"].id) in {card["id"] for card in response.data["cards"]}
    else:
        assert response.data["cards"] == []
    for card in response.data["cards"]:
        detail = client.get(path(org, f"members/{card['id']}/"))
        assert detail.status_code == 200, detail.data
        assert detail.data["card"] == card
        assert isinstance(detail.data["week_activity"], dict)


def test_member_details_require_team_read_permission(org):
    response = client_for(org["employee"]).get(path(org, f"members/{org['outsider'].id}/"))
    assert response.status_code == 403


def test_details_do_not_expose_admin_busy_inactive_or_non_workspace_people(org):
    grant(org["employee"], "Dashboard.Team.View")
    ticket(org, assignee=org["colleague"], status="in_progress")
    WorkspaceMember.objects.filter(workspace=org["workspace"], member=org["delegate"]).update(is_active=False)
    foreign = User.objects.create(username="foreign-team-detail", email="foreign-team@example.test")
    client = client_for(org["employee"])
    for user in (org["admin"], org["colleague"], org["delegate"], foreign):
        response = client.get(path(org, f"members/{user.id}/"))
        assert response.status_code == 404, response.data
        assert user.email not in str(response.data)


def test_company_card_read_does_not_grant_management_actions(org):
    grant(org["manager"], "Dashboard.Team.View")
    client = client_for(org["manager"])
    member_path = path(org, f"members/{org['employee'].id}/")
    assert client.get(member_path).status_code == 200
    assert client.patch(member_path, {"capacity": 10}, format="json").status_code == 403
    assert client.post(member_path + "remind/", {}, format="json").status_code == 403
    assert client.post(member_path + "assign/", {}, format="json").status_code == 403
