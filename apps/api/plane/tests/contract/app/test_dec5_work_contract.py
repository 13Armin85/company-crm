from datetime import timedelta
import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from plane.db.models import EntityRecord, Issue, ProjectMember
from plane.app.services.project_visibility import visible_project_records
from plane.app.services.access_control import sync_plane_membership
from plane.app.services.ticket_duration import duration_minutes
from plane.app.services import ticket_core
from .test_project_scoped_relations import scoped
from .test_entity_engine import engine, endpoint, make_entity, create_record
from .test_ticket_five import org, ticket, grant, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("data", [{"days": -1, "hours": 0}, {"days": 1, "hours": 24}, {"days": True, "hours": 0}, {"days": 0, "hours": 1.5}, {"days": 1, "hours": 0, "minutes": 4}])
def test_duration_rejects_non_whole_day_hour_values(data):
    with pytest.raises(ValidationError):
        duration_minutes(data)


def test_project_children_cannot_leak_through_custom_page_visibility(scoped, monkeypatch):
    workspace, actor, _, _, child, _, projects, children = scoped
    monkeypatch.setattr("plane.app.services.access_control.has_permission", lambda *a, **k: False)
    ProjectMember.objects.filter(project=projects[1], member=actor).delete()
    rows = visible_project_records(EntityRecord.objects.filter(entity=child), child, actor)
    assert str(children[0]["id"]) in {str(v) for v in rows.values_list("id", flat=True)}
    assert str(children[1]["id"]) not in {str(v) for v in rows.values_list("id", flat=True)}
    monkeypatch.setattr("plane.app.services.access_control.has_permission", lambda *a, **k: True)
    assert visible_project_records(EntityRecord.objects.filter(entity=child), child, actor).count() == 1


def test_create_budget_starts_on_work_and_freezes_at_completion(engine):
    workspace, actor, client = engine
    response = client.post(endpoint(workspace, "entities/ticket/records/"), {
        "subtype": "ticket-other", "values": {"title": "Budget acceptance"},
        "target_duration": {"days": 1, "hours": 2},
    }, format="json")
    assert response.status_code == 201, response.data
    issue = Issue.objects.get(id=response.data["id"])
    assert issue.target_minutes == 1560 and issue.target_started_at is None
    start = timezone.now()
    issue.status = "in_progress"
    Issue.objects.filter(pk=issue.pk).update(status=issue.status)
    ticket_core.on_saved(issue, ticket_core.TODO, False, now=start)
    issue.refresh_from_db()
    assert issue.target_at == start + timedelta(hours=26)
    assert not ticket_core.is_overdue(issue, start + timedelta(hours=25))
    assert ticket_core.is_overdue(issue, start + timedelta(hours=27))
    issue.status = "done"
    Issue.objects.filter(pk=issue.pk).update(status=issue.status)
    finish = start + timedelta(hours=27)
    ticket_core.on_saved(issue, ticket_core.IN_PROGRESS, False, now=finish)
    issue.refresh_from_db()
    assert issue.target_anchor_at is None
    assert issue.target_calendar["stopped_at"] == finish.isoformat()
    assert issue.target_anchor_minutes == -60


def test_administrator_permission_sync_does_not_restore_removed_membership(scoped):
    workspace, actor, _, _, _, _, projects, _ = scoped
    ProjectMember.objects.filter(project=projects[1], member=actor).delete()
    sync_plane_membership(workspace, actor)
    sync_plane_membership(workspace, actor)
    assert not ProjectMember.objects.filter(project=projects[1], member=actor, is_active=True).exists()


def test_personal_participation_and_view_all_still_require_project_membership(org):
    from plane.db.models import Project, State
    from plane.app.services.task_visibility import visible_issues
    workspace, member = org["workspace"], org["employee"]
    project = Project.objects.create(workspace=workspace, name="Restricted", identifier="REST")
    state = State.objects.create(workspace=workspace, project=project, name="باز", group="unstarted")
    issue = ticket(org, member, project=project, state=state)
    rows = Issue.objects.filter(workspace=workspace, id=issue.id)
    assert not visible_issues(rows, member, workspace.slug).exists()
    client = client_for(member)
    core_path = f"/api/workspaces/{workspace.slug}/tickets/{issue.id}/core/"
    assert client.get(core_path).status_code == 404
    grant(member, "Issue.ViewAll")
    assert not visible_issues(rows, member, workspace.slug).exists()
    assert client.get(core_path).status_code == 404
    ProjectMember.objects.create(project=project, member=member, role=15)
    assert visible_issues(rows, member, workspace.slug).exists()
    assert client.get(core_path).status_code == 200


def test_idle_cards_include_pending_work_but_exclude_in_progress_and_administrators(org):
    from plane.app.services.dashboard_team import idle_company_cards
    ticket(org, org["employee"], status="todo")
    ticket(org, org["colleague"], status="in_progress")
    cards = {row["id"]: row for row in idle_company_cards(org["workspace"])}
    assert str(org["employee"].id) in cards
    assert cards[str(org["employee"].id)]["label"] == "بدون انجام کار"
    assert str(org["colleague"].id) not in cards
    assert str(org["admin"].id) not in cards


def test_setting_day_hour_budget_after_start_keeps_the_original_start(org):
    member, workspace = org["employee"], org["workspace"]
    grant(member, "Ticket.TargetSet")
    issue = ticket(org, member)
    start = timezone.now() - timedelta(minutes=30)
    issue.status = "in_progress"
    Issue.objects.filter(pk=issue.pk).update(status=issue.status)
    ticket_core.on_saved(issue, ticket_core.TODO, False, now=start)
    issue.refresh_from_db()
    issue = ticket_core.set_target(workspace, member, issue.id, {"duration": {"days": 0, "hours": 2}, "reason": "زمان‌بندی"})
    assert issue.target_started_at == start
    assert issue.target_at == start + timedelta(hours=2)


def test_plain_project_lookup_fields_obey_membership_without_graph_edges(scoped, monkeypatch):
    from plane.db.models import EntityType
    workspace, actor, client, _, _, _, projects, _ = scoped
    entity, _ = make_entity((workspace, actor, client), [{"code": "project_lookup", "title": "پروژه", "kind": "relation", "relation_entity": EntityType.objects.get(workspace=workspace, code="project")}], code="plain-project-records")
    first = create_record((workspace, actor, client), entity, {"title": "Allowed", "project_lookup": str(projects[0].id)})
    hidden = create_record((workspace, actor, client), entity, {"title": "Hidden", "project_lookup": str(projects[1].id)})
    ProjectMember.objects.filter(project=projects[1], member=actor).delete()
    monkeypatch.setattr("plane.app.services.project_visibility.is_workspace_administrator", lambda *a: False)
    monkeypatch.setattr("plane.app.services.access_control.has_permission", lambda *a, **k: False)
    visible = {str(v) for v in visible_project_records(EntityRecord.objects.filter(entity=entity), entity, actor).values_list("id", flat=True)}
    assert first["id"] in visible and hidden["id"] not in visible
