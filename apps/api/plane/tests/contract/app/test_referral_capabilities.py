"""Referral action visibility and execution must share the same effective policy."""

import pytest

from plane.db.models import (
    IssueAssignee,
    OrganizationPermission,
    OrganizationRole,
    Project,
    ProjectMember,
    RolePermission,
    TicketRoutingDecision,
    UserOrganizationRole,
    UserPermissionException,
)
from .test_ticket_five import client_for, grant, org, refer_url, ticket  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def card(org, issue, actor):
    return client_for(actor).get(refer_url(org, issue, "core/"))


def refer(org, issue, actor, **extra):
    issue.refresh_from_db()
    return client_for(actor).post(
        refer_url(org, issue),
        {
            "revision": issue.revision,
            "user_id": str(org["colleague"].id),
            "set_deadline": True,
            "target_minutes": 240,
            **extra,
        },
        format="json",
    )


def make_admin(org, actor):
    role = OrganizationRole.objects.get(workspace=org["workspace"], system_key="admin")
    UserOrganizationRole.objects.get_or_create(workspace=org["workspace"], user=actor, role=role)


@pytest.mark.parametrize("kind", ["builtin_admin", "custom_role", "assignee", "unit_manager"])
def test_authorized_users_see_and_execute_combined_action(org, kind):
    actor = org["employee"]
    if kind == "builtin_admin":
        make_admin(org, actor)
    elif kind == "custom_role":
        grant(actor, "Issue.ViewAll", "Issue.ViewUnprojected", "Routing.Route", "Ticket.TargetSet")
    elif kind == "assignee":
        grant(actor, "Ticket.TargetSet")
    else:
        actor = org["manager"]
        grant(actor, "Routing.Route")
    issue = ticket(
        org,
        assignee=actor if kind == "assignee" else org["employee"] if kind == "unit_manager" else org["outsider"],
        creator=org["outsider"],
    )
    response = card(org, issue, actor)
    assert response.status_code == 200, response.data
    assert response.data["can"]["refer"] is True
    assert response.data["can"]["refer_with_deadline"] is True
    response = refer(org, issue, actor)
    assert response.status_code == 201, response.data
    issue.refresh_from_db()
    assert issue.target_minutes == 240
    assert set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True)) == {org["colleague"].id}


@pytest.mark.parametrize("route,target", [(False, False), (False, True), (True, False)])
def test_partial_permissions_do_not_authorize_combined_action_or_change_data(org, route, target):
    actor = org["outsider"]
    grant(
        actor,
        "Issue.ViewAll",
        "Issue.ViewUnprojected",
        *(["Routing.Route"] if route else []),
        *(["Ticket.TargetSet"] if target else []),
    )
    issue = ticket(org, assignee=org["employee"], target_minutes=120)
    response = card(org, issue, actor)
    assert response.status_code == 200, response.data
    assert response.data["can"]["refer"] is route
    assert response.data["can"]["refer_with_deadline"] is False
    revision = response.data["revision"]
    response = refer(org, issue, actor)
    assert response.status_code == 403, response.data
    issue.refresh_from_db()
    assert (issue.target_minutes, issue.revision) == (120, revision)
    assert IssueAssignee.objects.filter(issue=issue, assignee=org["employee"]).exists()
    assert not TicketRoutingDecision.objects.filter(issue=issue).exists()


def test_revoking_target_permission_updates_card_and_blocks_previously_authorized_write(org):
    actor = org["employee"]
    grant(actor, "Ticket.TargetSet")
    issue = ticket(org, assignee=actor)
    assert card(org, issue, actor).data["can"]["refer_with_deadline"] is True
    permission = OrganizationPermission.objects.get(workspace=org["workspace"], code="Ticket.TargetSet")
    RolePermission.objects.filter(role__user_roles__user=actor, permission=permission).delete()
    assert card(org, issue, actor).data["can"]["refer_with_deadline"] is False
    assert refer(org, issue, actor).status_code == 403


def test_direct_target_exception_is_honored_and_denial_revokes_the_action(org):
    actor = org["employee"]
    issue = ticket(org, assignee=actor)
    permission = OrganizationPermission.objects.get(workspace=org["workspace"], code="Ticket.TargetSet")
    exception = UserPermissionException.objects.create(
        workspace=org["workspace"], user=actor, permission=permission, effect="ALLOW"
    )
    assert card(org, issue, actor).data["can"]["refer_with_deadline"] is True
    grant(actor, "Ticket.TargetSet")
    exception.effect = "DENY"
    exception.save()
    assert card(org, issue, actor).data["can"]["refer_with_deadline"] is False
    assert refer(org, issue, actor).status_code == 403


@pytest.mark.parametrize("administrator", [False, True])
def test_existing_pending_referral_keeps_its_replacement_policy(org, administrator):
    actor = org["outsider"]
    grant(actor, "Issue.ViewAll", "Issue.ViewUnprojected", "Routing.Route", "Ticket.TargetSet")
    if administrator:
        make_admin(org, actor)
    issue = ticket(org, assignee=org["employee"])
    pending = TicketRoutingDecision.objects.create(
        issue=issue,
        outcome="referred",
        assigned_user=org["employee"],
        referred_by=org["colleague"],
        method="manual",
        response="pending",
    )
    response = card(org, issue, actor)
    assert response.data["can"]["replace_referral"] is administrator
    response = refer(org, issue, actor)
    assert response.status_code == (201 if administrator else 400), response.data
    pending.refresh_from_db()
    assert pending.response == ("forwarded" if administrator else "pending")


def test_builtin_admin_still_requires_project_membership_and_valid_recipient(org):
    actor = org["employee"]
    make_admin(org, actor)
    project = Project.objects.create(workspace=org["workspace"], name="Scoped project", identifier="SCOPED")
    issue = ticket(org, assignee=org["outsider"], project=project)
    assert card(org, issue, actor).status_code == 404
    assert refer(org, issue, actor).status_code == 404
    ProjectMember.objects.create(workspace=org["workspace"], project=project, member=actor, role=20)
    assert card(org, issue, actor).data["can"]["refer_with_deadline"] is True
    response = refer(org, issue, actor)
    assert response.status_code == 400, response.data
    issue.refresh_from_db()
    assert issue.target_minutes is None
    assert IssueAssignee.objects.filter(issue=issue, assignee=org["outsider"]).exists()
    ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org["colleague"], role=15)
    assert refer(org, issue, actor).status_code == 201
