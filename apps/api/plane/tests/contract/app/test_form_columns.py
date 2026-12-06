from copy import deepcopy

import pytest

from plane.db.models import SurfaceConfiguration
from .test_ticket_five import org, client_for, grant

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.mark.parametrize("columns", [1, 2, 3])
def test_native_column_setting_survives_reload_and_is_readable_without_designer_access(org, columns):
    admin = client_for(org["admin"])
    url = f'/api/workspaces/{org["workspace"].slug}/engine/surfaces/roles/'
    initial = admin.get(url)
    assert initial.status_code == 200, initial.data
    definition = {**initial.data["definition"], "form_columns": columns}
    saved = admin.put(url, {"revision": initial.data["revision"], "definition": definition}, format="json")
    assert saved.status_code == 200, saved.data
    grant(org["employee"], "Role.View")
    ordinary = client_for(org["employee"]).get(url)
    assert ordinary.status_code == 200, ordinary.data
    assert ordinary.data["form_columns"] == columns
    assert ordinary.data["schema"]["layout"]["columns"] == columns
    assert all(section["columns"] == columns for section in ordinary.data["schema"]["layout"]["sections"])
    assert SurfaceConfiguration.objects.get(workspace=org["workspace"], code="roles").definition["form_columns"] == columns
    denied = client_for(org["employee"]).put(url, {"revision": saved.data["revision"], "definition": definition}, format="json")
    assert denied.status_code == 403


@pytest.mark.parametrize("columns", [1, 2, 3])
def test_alias_surface_publishes_the_canonical_entity_form_and_uses_its_columns(org, columns):
    client = client_for(org["admin"])
    base = f'/api/workspaces/{org["workspace"].slug}/engine/'
    initial = client.get(base + "surfaces/task/")
    assert initial.status_code == 200, initial.data
    layout = deepcopy(initial.data["form"]["layout"])
    layout["columns"] = columns
    saved = client.put(base + "surfaces/task/", {
        "revision": initial.data["revision"], "definition": initial.data["definition"],
        "form": {"revision": initial.data["form"]["revision"], "layout": layout},
    }, format="json")
    assert saved.status_code == 200, saved.data
    grant(org["employee"], "Issue.View")
    ordinary = client_for(org["employee"]).get(base + "surfaces/task/")
    assert ordinary.status_code == 200, ordinary.data
    assert ordinary.data["form"] is None
    assert ordinary.data["form_columns"] == columns
    schema = client.get(base + "entities/ticket/schema/")
    assert schema.status_code == 200, schema.data
    assert schema.data["layout"]["columns"] == columns
    assert all(section["columns"] == columns for section in schema.data["layout"]["sections"])


@pytest.mark.parametrize("columns", [0, 4, True, False, None, "2", 1.5, [], {}])
def test_invalid_native_columns_are_rejected_without_changing_configuration(org, columns):
    client = client_for(org["admin"])
    url = f'/api/workspaces/{org["workspace"].slug}/engine/surfaces/roles/'
    initial = client.get(url)
    response = client.put(url, {"revision": initial.data["revision"], "definition": {
        **initial.data["definition"], "form_columns": columns,
    }}, format="json")
    assert response.status_code == 400, response.data
    current = client.get(url)
    assert current.data["revision"] == initial.data["revision"]
    assert current.data["definition"] == initial.data["definition"]
