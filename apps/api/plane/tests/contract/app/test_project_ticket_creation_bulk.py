"""Project ticket routing uses company management without exposing other work."""

import pytest

from plane.db.models import EntityRecord, EntityType, Issue, IssueAssignee, Project, ProjectMember, State
from plane.utils.work_statuses import WORK_STATUSES
from .test_ticket_five import client_for, grant, org as org, ticket
from .test_workflow_ticket_operations import configured

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def project_for(org, identifier):
    project = Project.objects.create(workspace=org["workspace"], name=identifier, identifier=identifier)
    ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org["employee"], role=15)
    for code, title, group in WORK_STATUSES:
        State.objects.create(
            workspace=org["workspace"], project=project, name=title, group=group, default=code == "todo"
        )
    return project


def create(org, project, recipient, subtype="ticket-other", actor=None):
    return client_for(actor or org["employee"]).post(
        f"/api/workspaces/{org['workspace'].slug}/engine/entities/ticket/records/",
        {
            "subtype": subtype,
            "values": {
                "title": "Project routing contract",
                "project": str(project.pk),
                "ticket_assignees": [str(recipient.pk)],
            },
        },
        format="json",
    )


@pytest.mark.parametrize("identifier", ["FIN", "URB", "OTHER"])
@pytest.mark.parametrize("receiver", ["manager", "upper"])
def test_project_member_can_create_for_organizational_manager_with_project_membership_in_every_project(
    org, identifier, receiver
):
    grant(org["employee"], "Project.View")
    project = project_for(org, identifier)
    ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org[receiver], role=15)
    result = create(org, project, org[receiver])
    assert result.status_code == 201, result.data
    issue = Issue.objects.get(pk=result.data["id"])
    assert issue.project_id == project.pk
    assert IssueAssignee.objects.get(issue=issue).assignee_id == org[receiver].pk
    assert ProjectMember.objects.filter(project=project, member=org[receiver], is_active=True).exists()


def test_unrelated_nonmember_cannot_be_selected_as_project_recipient(org):
    grant(org["employee"], "Project.View")
    project = project_for(org, "DENY")
    result = create(org, project, org["outsider"])
    assert result.status_code == 400, result.data
    assert not Issue.objects.filter(project=project).exists()


def test_project_referral_offers_and_assigns_active_organizational_manager(org):
    grant(org["employee"], "Project.View")
    project = project_for(org, "REFER")
    ProjectMember.objects.create(workspace=org["workspace"], project=project, member=org["manager"], role=15)
    result = create(org, project, org["employee"])
    assert result.status_code == 201, result.data
    issue = Issue.objects.get(pk=result.data["id"])
    client = client_for(org["employee"])
    base = f"/api/workspaces/{org['workspace'].slug}/tickets/{issue.pk}/"
    detail = client.get(base + "core/")
    assert detail.status_code == 200, detail.data
    assert str(org["manager"].pk) in detail.data["referral_targets"]
    assert str(org["outsider"].pk) not in detail.data["referral_targets"]
    referral = client.post(base + "refer/", {"user_id": str(org["manager"].pk)}, format="json")
    assert referral.status_code == 201, referral.data
    assert IssueAssignee.objects.get(issue=issue).assignee_id == org["manager"].pk


def test_inactive_manager_cannot_receive_project_work(org):
    grant(org["employee"], "Project.View")
    project = project_for(org, "INACTIVE")
    org["manager"].is_active = False
    org["manager"].save(update_fields=["is_active"])
    result = create(org, project, org["manager"])
    assert result.status_code == 400, result.data
    assert not Issue.objects.filter(project=project).exists()


def test_organizational_project_manager_cannot_create_without_membership(org):
    grant(org["manager"], "Project.View")
    project = project_for(org, "HEAD")
    result = create(org, project, org["manager"], actor=org["manager"])
    assert result.status_code == 400, result.data
    assert not Issue.objects.filter(project=project).exists()
    assert not ProjectMember.objects.filter(project=project, member=org["manager"]).exists()


@pytest.mark.parametrize("subtype", ["ticket-bug", "ticket-feature"])
def test_bulk_status_rejects_workflow_receiver_outside_project(org, subtype):
    entity, issue, instance, states = configured(org, subtype, True)
    ProjectMember.objects.filter(project=issue.project, member=org["manager"]).update(is_active=False)
    instance.status = "completed"
    instance.save(update_fields=["status"])
    result = client_for(org["manager"]).post(
        f"/api/workspaces/{org['workspace'].slug}/tickets/bulk/",
        {"ids": [str(issue.pk)], "action": "status", "status": "in_progress"},
        format="json",
    )
    assert result.status_code == 404, result.data
    issue.refresh_from_db()
    assert issue.state_id != states["in_progress"].pk
    assert IssueAssignee.objects.get(issue=issue).assignee_id == org["manager"].pk


def test_bulk_status_changes_all_fifty_tickets_and_preserves_receivers(org):
    grant(org["employee"], "Project.View")
    project = project_for(org, "BULK")
    state = State.objects.get(project=project, name="باز")
    issues = []
    entity = EntityType.objects.get(workspace=org["workspace"], code="ticket")
    for index in range(50):
        issue = Issue.objects.create(
            workspace=org["workspace"], project=project, state=state, name=f"Bulk {index}", created_by=org["employee"]
        )
        IssueAssignee.objects.create(workspace=org["workspace"], project=project, issue=issue, assignee=org["employee"])
        EntityRecord.objects.update_or_create(
            entity=entity,
            source_id=issue.pk,
            defaults={
                "workspace": org["workspace"],
                "number": f"BULK-{index}",
                "subtype": EntityType.objects.get(workspace=org["workspace"], code="ticket-other"),
            },
        )
        issues.append(str(issue.pk))
    result = client_for(org["employee"]).post(
        f"/api/workspaces/{org['workspace'].slug}/tickets/bulk/",
        {"ids": issues, "action": "status", "status": "in_progress"},
        format="json",
    )
    assert result.status_code == 200, result.data
    assert result.data["count"] == 50
    assert Issue.objects.filter(pk__in=issues, state__name="در حال انجام").count() == 1
    assert Issue.objects.filter(pk__in=issues, state__semantic_code="queued").count() == 49
    assert len(result.data["records"]) == 50
    assert IssueAssignee.objects.filter(issue_id__in=issues, assignee=org["employee"]).count() == 50


def test_bulk_status_maps_different_project_state_ids_and_english_titles(org):
    grant(org["employee"], "Project.View")
    projects = [project_for(org, identifier) for identifier in ["ONE", "TWO"]]
    second_state = State.objects.get(project=projects[1], name="در حال انجام")
    second_state.name = "In Progress"
    second_state.save(update_fields=["name"])
    issues = [
        ticket(org, assignee=org["employee"], project=project, state=State.objects.get(project=project, name="باز"))
        for project in projects
    ]
    response = client_for(org["employee"]).post(
        f"/api/workspaces/{org['workspace'].slug}/tickets/bulk/",
        {"ids": [str(issue.pk) for issue in issues], "action": "status", "status": "in_progress"},
        format="json",
    )
    assert response.status_code == 200, response.data
    for issue in issues:
        issue.refresh_from_db()
        assert issue.state.semantic_code == (
            "in_progress" if str(issue.pk) == max(str(item.pk) for item in issues) else "queued"
        )
    assert State.objects.get(pk=second_state.pk).name == "In Progress"


def test_bulk_status_rolls_back_first_write_if_later_ticket_fails(org, monkeypatch):
    from rest_framework.exceptions import ValidationError
    from plane.app.services import entity_records

    issues = [ticket(org, assignee=org["employee"]) for _ in range(2)]
    original = entity_records.save_record
    calls = []

    def fail_second(*args, **kwargs):
        calls.append(kwargs["identifier"])
        if len(calls) == 2:
            raise ValidationError("Synthetic later failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(entity_records, "save_record", fail_second)
    response = client_for(org["employee"]).post(
        f"/api/workspaces/{org['workspace'].slug}/tickets/bulk/",
        {"ids": [str(issue.pk) for issue in issues], "action": "status", "status": "in_progress"},
        format="json",
    )
    assert response.status_code == 400, response.data
    assert len(calls) == 2
    assert set(Issue.objects.filter(pk__in=[issue.pk for issue in issues]).values_list("status", flat=True)) == {"todo"}
