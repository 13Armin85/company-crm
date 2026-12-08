import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.db.models import EntityRecord, EntityType, Project, State
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def numbered(org, number, *, project=None, state=None, assignee=None):
    item = ticket(org, assignee or org["employee"], project=project, state=state)
    entity = EntityType.objects.get(workspace=org["workspace"], code="ticket", parent__isnull=True)
    row, _ = EntityRecord.objects.get_or_create(entity=entity, source_id=item.id, defaults={"workspace": org["workspace"], "number": number})
    EntityRecord.objects.filter(pk=row.pk).update(number=number)
    return item, row


def page(org, user="admin", **params):
    return client_for(org[user]).get(f'/api/workspaces/{org["workspace"].slug}/tasks/table/', {"view": "all", "tabs": "unified", "tab": "all", "include_counts": "false", **params})


@pytest.mark.parametrize("project_work", [False, True])
def test_task_table_returns_the_ticket_number_and_clears_it_for_missing_sidecars(org, project_work):
    project = Project.objects.create(workspace=org["workspace"], name="Numbered project", identifier="NUM") if project_work else None
    state = State.objects.create(workspace=org["workspace"], project=project, name="Todo", group="unstarted") if project else None
    item, row = numbered(org, "TT000123", project=project, state=state)
    response = page(org)
    assert response.status_code == 200, response.data
    result = next(value["item"] for value in response.data["results"] if str(value["item"]["id"]) == str(item.id))
    assert result["work_number"] == "TT000123"
    row.delete()
    response = page(org)
    result = next(value["item"] for value in response.data["results"] if str(value["item"]["id"]) == str(item.id))
    assert result["work_number"] is None
    assert result["sequence_id"] == item.sequence_id


def test_project_ticket_numbers_are_loaded_in_batches_without_per_card_queries(org):
    project = Project.objects.create(workspace=org["workspace"], name="Numbered project", identifier="NUM")
    state = State.objects.create(workspace=org["workspace"], project=project, name="Todo", group="unstarted")
    first, _ = numbered(org, "TT000001", project=project, state=state)
    with CaptureQueriesContext(connection) as single:
        response = page(org)
    assert response.status_code == 200
    for index in range(2, 8):
        numbered(org, f"TT{index:06}", project=project, state=state)
    with CaptureQueriesContext(connection) as multiple:
        response = page(org)
    assert response.status_code == 200
    assert len(response.data["results"]) == 7
    assert all(value["item"]["work_number"].startswith("TT") for value in response.data["results"])
    assert len(multiple) <= len(single) + 4, (len(single), len(multiple))


def test_ticket_numbers_keep_personal_visibility(org):
    visible, _ = numbered(org, "TT-PERSONAL")
    hidden, _ = numbered(org, "TT-PRIVATE", assignee=org["colleague"])
    response = page(org, user="employee", view="mine")
    assert response.status_code == 200, response.data
    assert any(value["item"]["work_number"] == "TT-PERSONAL" for value in response.data["results"])
    assert all(str(value["item"]["id"]) != str(hidden.id) for value in response.data["results"])
