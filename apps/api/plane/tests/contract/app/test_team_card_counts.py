from datetime import timedelta

import pytest
from django.utils import timezone

from plane.app.services.dashboard_team import company_workload, idle_company_cards
from plane.db.models import Issue, IssueAssignee, Project, ProjectMember, State
from .test_ticket_five import org, ticket, grant, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture(autouse=True)
def programmer_roles(org):
    from plane.db.models import OrganizationRole, UserOrganizationRole
    role = OrganizationRole.objects.create(workspace=org["workspace"], name="برنامه نویس شهرسازی")
    for key in ["employee", "colleague"]:
        UserOrganizationRole.objects.create(workspace=org["workspace"], user=org[key], role=role)


def test_counts_use_current_assignments_and_real_deadlines(org):
    user, now = org["employee"], timezone.now()
    first = ticket(org, user, status="todo")
    ticket(org, user, status="queued")
    # A legacy date deadline remains overdue during review; duration clocks pause
    # outside the explicit in-progress status (covered separately below).
    late = ticket(org, user, status="review", target_date=(now - timedelta(days=1)).date())
    doing = ticket(org, user, status="in_progress")
    Issue.objects.filter(pk=doing.pk).update(assignee=user)  # Both assignment representations must not double count.
    for code in ("done", "closed", "test_passed", "duplicate", "impossible"):
        ticket(org, user, status=code, target_date=(now - timedelta(days=1)).date())
    ticket(org, user, status="todo", archived_at=now)
    ticket(org, user, status="todo", is_draft=True)
    counts = company_workload(org["workspace"], now=now)[user.id]
    assert counts == {"open_count": 4, "in_progress_count": 1, "overdue_count": 1}
    assert str(user.id) not in {card["id"] for card in idle_company_cards(org["workspace"], now=now)}
    Issue.objects.filter(pk=doing.pk).update(status="done")
    card = next(card for card in idle_company_cards(org["workspace"], now=now) if card["id"] == str(user.id))
    assert card["open_count"] == 3 and card["in_progress_count"] == 0 and card["overdue_count"] == 1
    assert not card["active_tasks"]


def test_duration_overdue_count_pauses_outside_in_progress(org):
    user, now = org["employee"], timezone.now()
    item = ticket(org, user, status="review")
    Issue.objects.filter(pk=item.pk).update(
        target_minutes=60, target_anchor_at=now - timedelta(hours=2), target_at=now - timedelta(hours=1)
    )
    counts = company_workload(org["workspace"], now=now)[user.id]
    assert counts == {"open_count": 1, "in_progress_count": 0, "overdue_count": 0}
    Issue.objects.filter(pk=item.pk).update(status="in_progress")
    counts = company_workload(org["workspace"], now=now)[user.id]
    assert counts == {"open_count": 1, "in_progress_count": 1, "overdue_count": 1}


def test_referral_does_not_count_stale_or_deleted_assignment(org):
    employee, colleague = org["employee"], org["colleague"]
    item = ticket(org, employee, status="todo")
    Issue.objects.filter(pk=item.pk).update(assignee=employee)
    IssueAssignee.objects.filter(issue=item).delete()
    IssueAssignee.objects.create(workspace=org["workspace"], issue=item, assignee=colleague)
    counts = company_workload(org["workspace"])
    assert counts[employee.id]["open_count"] == 0
    assert counts[colleague.id]["open_count"] == 1


def test_project_state_counts_and_member_detail_match_cards(org):
    workspace, user, manager = org["workspace"], org["employee"], org["admin"]
    project = Project.objects.create(workspace=workspace, name="Card project", identifier="CARDS")
    for member in (user, manager):
        ProjectMember.objects.create(workspace=workspace, project=project, member=member, role=15)
    pending = State.objects.create(workspace=workspace, project=project, name="باز", group="unstarted")
    testing = State.objects.create(workspace=workspace, project=project, name="در حال تست", group="started")
    doing = State.objects.create(workspace=workspace, project=project, name="در حال انجام", group="started")
    ticket(org, user, project=project, state=pending)
    item = ticket(org, user, project=project, state=testing)
    counts = company_workload(workspace)[user.id]
    assert counts == {"open_count": 2, "in_progress_count": 0, "overdue_count": 0}
    client = client_for(manager)
    base = f"/api/workspaces/{workspace.slug}/dashboard/team/"
    cards = client.get(base)
    assert cards.status_code == 200
    card = next(card for card in cards.data["cards"] if card["id"] == str(user.id))
    detail = client.get(base + f"members/{user.id}/")
    assert detail.status_code == 200 and detail.data["card"] == card
    Issue.objects.filter(pk=item.pk).update(state=doing)
    assert company_workload(workspace)[user.id]["in_progress_count"] == 1
    assert str(user.id) not in {card["id"] for card in idle_company_cards(workspace)}
    detail = client.get(base + f"members/{user.id}/")
    assert detail.status_code == 200 and detail.data["card"]["in_progress_count"] == 1
    assert [row['id'] for row in detail.data['card']['active_tasks']] == [str(item.pk)]
    idle = client.get(base, {"availability": "idle"})
    assert str(user.id) not in {card["id"] for card in idle.data["cards"]}


def test_team_requires_permission_and_does_not_expose_admins(org):
    workspace = org["workspace"]
    grant(org["manager"], "Role.Permission.Assign")
    ids = {card["id"] for card in idle_company_cards(workspace)}
    assert str(org["admin"].id) not in ids and str(org["manager"].id) not in ids
    assert client_for(org["employee"]).get(f"/api/workspaces/{workspace.slug}/dashboard/team/").status_code == 403


def test_scoped_workload_preserves_authoritative_assignment_fallback(org):
    employee, outsider = org["employee"], org["outsider"]
    item = ticket(org, outsider, status="todo")
    Issue.objects.filter(pk=item.pk).update(assignee=employee)
    ticket(org, employee, status="todo")
    expected = company_workload(org["workspace"])[employee.id]
    scoped = company_workload(org["workspace"], user_ids=[employee.id])
    assert set(scoped) == {employee.id}
    assert scoped[employee.id] == expected == {"open_count": 1, "in_progress_count": 0, "overdue_count": 0}
