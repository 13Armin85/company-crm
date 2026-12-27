import pytest
from plane.db.models import TicketRoutingDecision
from .test_ticket_five import org, ticket, client_for, grant, refer_url  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("actor", ["admin", "manager", "employee", "outsider"])
def test_page_capabilities_match_each_visible_tickets_authoritative_card(org, actor):
    issue = ticket(org, org["employee"])
    TicketRoutingDecision.objects.create(
        issue=issue,
        outcome="referred",
        assigned_user=org["employee"],
        referred_by=org["colleague"],
        method="manual",
        response="pending",
    )
    client = client_for(org[actor])
    page = client.get(
        f"/api/workspaces/{org['workspace'].slug}/tasks/table/",
        {"view": "all", "tabs": "unified", "tab": "all", "include_counts": "false"},
    )
    assert page.status_code == 200
    for row in page.data["results"]:
        identifier = row["item"]["id"]
        response = client.get(f"/api/workspaces/{org['workspace'].slug}/tickets/{identifier}/core/")
        assert response.status_code == 200
        access = row["item"]["referral_access"]
        for key in ("refer", "refer_with_deadline", "replace_referral"):
            assert access[key] == response.data["can"][key], (actor, key)
        assert access["has_pending_referral"] == bool(response.data["active_referral"])


def test_page_capabilities_change_when_target_grant_is_added(org):
    issue = ticket(org, org["employee"])
    client = client_for(org["employee"])
    path = f"/api/workspaces/{org['workspace'].slug}/tasks/table/"
    params = {"view": "mine", "tabs": "unified", "include_counts": "false"}
    first = client.get(path, params).data["results"][0]["item"]["referral_access"]
    assert first["refer"] and not first["refer_with_deadline"]
    grant(org["employee"], "Ticket.TargetSet")
    assert client.get(path, params).data["results"][0]["item"]["referral_access"]["refer_with_deadline"]
