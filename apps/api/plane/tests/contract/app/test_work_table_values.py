import json
from copy import deepcopy

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.db.models import EntityRecord, EntityType, FieldDefinition, FormLayout, FormVersion, IssueAssignee, OrganizationRole
from .test_ticket_five import org, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def create_record(org, title):
    response = client_for(org["admin"]).post(f'/api/workspaces/{org["workspace"].slug}/engine/entities/ticket/records/', {
        "subtype": "ticket-other", "values": {"title": title},
    }, format="json")
    assert response.status_code == 201, response.data
    return str(response.data["id"])


def values(org, identifiers, *, user="admin", columns=None):
    params = {"ids": ",".join(identifiers)}
    if columns is not None:
        params["columns"] = columns
    return client_for(org[user]).get(f'/api/workspaces/{org["workspace"].slug}/engine/surfaces/ticket/values/', params)


def test_projected_work_values_match_legacy_values_and_do_not_grow_per_row(org):
    identifiers = [create_record(org, f"Projection {index}") for index in range(6)]
    legacy = values(org, identifiers)
    assert legacy.status_code == 200
    with CaptureQueriesContext(connection) as single:
        one = values(org, identifiers[:1], columns="title,project,assignee,priority")
    with CaptureQueriesContext(connection) as many:
        response = values(org, identifiers, columns="title,project,assignee,priority")
    assert one.status_code == response.status_code == 200, response.data
    wanted = {"title", "project", "assignee", "priority"}
    expected = {key: {code: value for code, value in data.items() if code in wanted} for key, data in legacy.data["values"].items()}
    assert response.data["values"] == expected
    assert len(many) <= len(single) + 8, (len(single), len(many))


def test_projection_keeps_record_and_field_permissions_and_legacy_imports(org):
    mine, hidden = create_record(org, "Visible projection"), create_record(org, "Other projection")
    IssueAssignee.objects.create(workspace=org["workspace"], issue_id=mine, assignee=org["employee"])
    entity = EntityType.objects.get(workspace=org["workspace"], code="ticket", parent__isnull=True)
    field = FieldDefinition.objects.create(workspace=org["workspace"], code="table_private_note", title="Private note", kind="short_text")
    restricted = OrganizationRole.objects.create(workspace=org["workspace"], name="Private reader")
    form = FormLayout.objects.get(entity=entity)
    layout = deepcopy(form.published.schema)
    layout["sections"][0]["bindings"].append({"field": field.code, "view_roles": [str(restricted.id)]})
    form.published = FormVersion.objects.create(layout=form, number=form.published.number + 1, schema=layout)
    form.save()
    sidecar = EntityRecord.objects.get(entity=entity, source_id=mine)
    sidecar.data = {**sidecar.data, field.code: "private-content"}
    sidecar.save()
    response = values(org, [mine, hidden], user="employee", columns="title,table_private_note")
    assert response.status_code == 200, response.data
    assert set(response.data["values"]) == {mine}
    assert response.data["values"][mine]["title"] == "Visible projection"
    assert "private-content" not in json.dumps(response.data)
    assert field.code not in response.data["values"][mine]
    # Soft-deleted sidecars can occur in legacy imports; native read access survives.
    sidecar.delete()
    imported = values(org, [mine], user="employee", columns="title")
    assert imported.status_code == 200 and imported.data["values"][mine]["title"] == "Visible projection"


@pytest.mark.parametrize("columns", ["", "title.invalid", "title;DROP", ",".join(f"c{index}" for index in range(81))])
def test_invalid_projection_is_rejected(org, columns):
    response = values(org, [], columns=columns)
    assert response.status_code == 400, response.data
