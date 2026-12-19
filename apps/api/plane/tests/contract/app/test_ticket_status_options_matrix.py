import pytest

from plane.db.models import EntityRecord, EntityType, Project, ProjectMember, State
from plane.utils.work_statuses import WORK_STATUSES
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("subtype", ["ticket-bug", "ticket-feature", "ticket-administrative", "ticket-phone"])
@pytest.mark.parametrize("project_work", [True, False])
def test_all_offered_statuses_save_for_each_ticket_type(org, subtype, project_work, settings):
    settings.WEB_URL = "http://testserver"
    workspace, actor = org["workspace"], org["employee"]
    entity = EntityType.objects.get(workspace=workspace, code="ticket", parent__isnull=True)
    project = None
    states = {}
    if project_work:
        project = Project.objects.create(workspace=workspace, name="Status matrix", identifier="STM")
        ProjectMember.objects.create(workspace=workspace, project=project, member=actor, role=15)
        states = {code: State.objects.create(workspace=workspace, project=project, name=title, group=group) for code, title, group in WORK_STATUSES}
    issue = ticket(org, actor, creator=actor, project=project, state=states.get("todo"))
    row, _ = EntityRecord.objects.update_or_create(entity=entity, source_id=issue.pk, defaults={
        "workspace": workspace, "subtype": EntityType.objects.get(workspace=workspace, code=subtype), "number": f"MATRIX-{issue.sequence_id}",
    })
    client = client_for(actor)
    prefix = f"/api/workspaces/{workspace.slug}/"
    core = client.get(prefix + f"tickets/{issue.id}/core/")
    assert core.status_code == 200 and core.data["status"]["can_change"], core.data
    status = core.data["status"]
    assert len(status["options"]) > 2
    for option in status["options"]:
        row.refresh_from_db()
        response = client.patch(prefix + f"engine/entities/ticket/records/{issue.id}/", {
            "revision": row.revision, "values": {status["field"]: option["id"]},
        }, format="json")
        assert response.status_code == 200, (subtype, project_work, option, response.data)
        issue.refresh_from_db()
        assert (str(issue.state_id) if project_work else issue.status) == option["id"]


def test_workflow_status_menu_does_not_offer_terminal_status_that_skips_stage(org, settings):
    from .test_workflow_ticket_operations import configured
    settings.WEB_URL = "http://testserver"
    entity, issue, instance, states = configured(org, "ticket-feature", False)
    prefix = f"/api/workspaces/{org['workspace'].slug}/"
    client = client_for(org["manager"])
    response = client.get(prefix + f"tickets/{issue.id}/core/")
    assert not response.data["status"]["can_change"]
    assert [row["id"] for row in response.data["status"]["options"]] == [issue.status]
    assert client.post(prefix + f"tickets/{issue.id}/refer/", {"user_id": str(org['colleague'].id)}, format="json").status_code == 201
    status = client_for(org["colleague"]).get(prefix + f"tickets/{issue.id}/core/").data["status"]
    ids = {row["id"] for row in status["options"]}
    assert status["can_change"] and {"in_progress", "done"} <= ids
    assert "closed" not in ids
