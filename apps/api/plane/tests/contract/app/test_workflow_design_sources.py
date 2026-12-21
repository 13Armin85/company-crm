"""Reachable native approval designers and form-driven correspondence states."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from plane.app.services import workflow_engine as workflows
from plane.app.services.leave_requests import LeaveRequestSource
from plane.db.models import EntityType, FieldDefinition, LeaveRequest, LeaveRequestVersion, LookupCategory, LookupValue
from .test_entity_engine import engine, make_entity
from .test_unit_manager_followup import publish

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_workflow_designer_metadata_keeps_secrets_defaults_and_private_status_domains_out(engine):
    from plane.db.models import OrganizationRole
    from .test_ticket_five import person, client_for

    workspace, _, admin = engine
    category = LookupCategory.objects.create(workspace=workspace, code="private-route-state", title="Restricted domain")
    LookupValue.objects.create(category=category, code="restricted", title="Private status value")
    restricted = OrganizationRole.objects.create(workspace=workspace, name="Restricted metadata reader")
    entity, _ = make_entity(engine, code="metadata-privacy", fields=[
        {"code": "secret_input", "title": "Secret input", "kind": "short_text", "config": {"secret": True, "default": "DO-NOT-EXPOSE-SECRET"}},
        {"code": "public_input", "title": "Public input", "kind": "short_text", "config": {"default": "DO-NOT-EXPOSE-DEFAULT"}},
        {"code": "private_state", "title": "Private state", "kind": "select", "lookup": category,
         "config": {"lookup_codes": True}, "binding": {"view_roles": [str(restricted.pk)]}},
    ])
    path = f"/api/workspaces/{workspace.slug}/workflows/meta/"
    for client, private_allowed in ((admin, True), (client_for(person(workspace, "metadata-reader", codes=["Workflow.View"])), False)):
        response = client.get(path, {"entity": entity.code, "status_field": "private_state"})
        assert response.status_code == 200, response.data
        assert "DO-NOT-EXPOSE" not in str(response.data)
        assert "secret_input" not in {field["code"] for field in response.data["fields"]}
        assert ("private_state" in {field["code"] for field in response.data["fields"]}) is private_allowed
        if not private_allowed:
            assert response.data["statuses"] == [] and response.data["status_fields"] == []
            assert "Private status value" not in str(response.data)


def test_native_leave_pages_point_to_their_real_workflow_and_do_not_expose_generic_crud(engine):
    workspace, _, client = engine
    base = f"/api/workspaces/{workspace.slug}/"
    catalog = client.get(base + "engine/catalog/", {"designer": "true"})
    source = next(row for row in catalog.data["entities"] if row["adapter"] == "leave_request")
    assert source["design_capabilities"] == {"form": False, "table": False, "workflow": True}
    expected = [{"code": source["code"], "title": source["title"]}]
    for code in ("leave-requests", "leave-versions"):
        schema = client.get(base + f"engine/surfaces/{code}/")
        assert schema.status_code == 200 and schema.data["workflow_targets"] == expected
    meta = client.get(base + "workflows/meta/", {"entity": source["code"]})
    assert meta.status_code == 200
    for code in ("surface:leave-requests", "surface:leave-versions"):
        assert next(row for row in meta.data["support_matrix"] if row["code"] == code)["design_targets"] == expected
    fields = {field["code"]: field for field in meta.data["fields"]}
    assert fields["duration_days"]["kind"] == "integer"
    assert fields["substitute"]["kind"] == "user"
    assert fields["mode"]["choices"] == [{"id": code, "title": title} for code, title in LeaveRequestVersion.Mode.choices]
    assert client.get(base + f"engine/entities/{source['code']}/records/").status_code == 404


@pytest.mark.parametrize("mode", ["daily", "hourly"])
def test_leave_workflow_conditions_receive_actual_request_values_and_edited_labels(engine, mode):
    workspace, actor, client = engine
    base = f"/api/workspaces/{workspace.slug}/"
    surface = client.get(base + "engine/surfaces/leave-requests/").data
    definition = surface["definition"]
    definition["native"]["reason"] = {"title": "شرح درخواست قابل تنظیم"}
    saved = client.put(base + "engine/surfaces/leave-requests/", {"revision": surface["revision"], "definition": definition}, format="json")
    assert saved.status_code == 200, saved.data
    source = EntityType.objects.get(workspace=workspace, adapter="leave_request")
    fields = workflows.entity_fields(source)
    assert fields["reason"]["title"] == "شرح درخواست قابل تنظیم"
    request = LeaveRequest.objects.create(workspace=workspace, requester=actor, number=f"LR-{mode}")
    begins = datetime(2026, 12, 14, 8, 0, tzinfo=ZoneInfo("Asia/Tehran"))
    LeaveRequestVersion.objects.create(request=request, number=1, mode=mode,
        start_date=begins.date(), end_date=begins.date(), starts_at=begins, ends_at=begins + timedelta(hours=2),
        reason="متن واقعی درخواست", substitute=actor, duration_days=3 if mode == "daily" else None,
        duration_minutes=120 if mode == "hourly" else None)
    values = workflows.record_values(source, None, request)
    assert values["mode"] == mode and values["reason"] == "متن واقعی درخواست"
    assert values["requester"] == values["substitute"] == str(actor.id)
    assert values["start_date"] == begins.date().isoformat()
    if mode == "hourly":
        assert values["start_time"] == "08:00" and values["end_time"] == "10:00"
    route = client.post(base + "workflows/definitions/", {"entity": source.code, "title": "Native conditional route"}, format="json")
    assert route.status_code == 201, route.data
    version = route.data["versions"][0]
    graph = version["graph"]
    from plane.db.models import OrganizationRole
    for step in graph["steps"]:
        if step.get("assignee", {}).get("type") == "role":
            step["assignee"]["role_id"] = str(OrganizationRole.objects.filter(workspace=workspace, is_active=True).first().pk)
    graph["transitions"][0]["condition"] = {"field": "mode", "op": "eq", "value": mode}
    graph["transitions"].append({"code": "alternative", "from": "request", "to": "approved", "kind": "advance",
        "label": "مسیر دیگر", "condition": {"field": "mode", "op": "ne", "value": mode}})
    checked = client.post(base + f"workflows/versions/{version['id']}/validate/", {"graph": graph}, format="json")
    assert checked.status_code == 200 and checked.data["valid"], checked.data


def test_new_correspondence_uses_the_published_forms_status_domain_and_allows_explicit_selection(engine):
    workspace, _, client = engine
    base = f"/api/workspaces/{workspace.slug}/"
    created = client.post(base + "engine/pages/", {"code": "custom-letter", "title": "مکاتبهٔ آزمایشی", "category": "correspondence"}, format="json")
    assert created.status_code == 201 and created.data["internal_correspondence"], created.data
    entity = EntityType.objects.get(workspace=workspace, code="custom-letter")
    category = LookupCategory.objects.create(workspace=workspace, code="letter-decisions", title="تصمیم‌های مکاتبه")
    for index, code in enumerate(("queued", "accepted", "declined")):
        LookupValue.objects.create(category=category, code=code, title=f"عنوان {code}", position=index)
    FieldDefinition.objects.create(workspace=workspace, code="custom_decision", title="تصمیم مکاتبه", kind="select",
        lookup=category, config={"lookup_codes": True})
    layout = {"sections": [{"id": "main", "bindings": [{"field": "title"}, {"field": "custom_decision"}]}]}
    publish(client, workspace, entity, layout)
    meta = client.get(base + "workflows/meta/", {"entity": entity.code})
    assert meta.status_code == 200 and meta.data["status_field"] == ""
    assert meta.data["status_fields"] == [{"code": "custom_decision", "title": "تصمیم مکاتبه"}]
    assert meta.data["statuses"] == []
    selected = client.get(base + "workflows/meta/", {"entity": entity.code, "status_field": "custom_decision"})
    assert [row["code"] for row in selected.data["statuses"]] == ["queued", "accepted", "declined"]
    target = next(row for row in meta.data["support_matrix"] if row["code"] == "internal_correspondence")
    assert {row["code"] for row in target["design_targets"]} == {entity.code}
    route = client.post(base + "workflows/definitions/", {"entity": entity.code, "title": "مسیر قابل تنظیم",
        "settings": {"status_field": "custom_decision"}}, format="json")
    assert route.status_code == 201 and route.data["settings"]["status_field"] == "custom_decision", route.data
    version_id = route.data["versions"][0]["id"]
    published = client.post(base + f"workflows/versions/{version_id}/publish/", {}, format="json")
    assert published.status_code == 200, published.data
    # A second domain is selected explicitly; it is never confused with the first.
    other = LookupCategory.objects.create(workspace=workspace, code="another-domain", title="تصمیم دوم")
    LookupValue.objects.create(category=other, code="another", title="گزینهٔ متفاوت")
    FieldDefinition.objects.create(workspace=workspace, code="other_decision", title="تصمیم دوم", kind="select", lookup=other,
        config={"lookup_codes": True})
    layout["sections"][0]["bindings"].append({"field": "other_decision"})
    publish(client, workspace, entity, layout)
    selected = client.get(base + "workflows/meta/", {"entity": entity.code, "status_field": "other_decision"})
    assert selected.status_code == 200 and selected.data["statuses"] == [{"code": "another", "title": "گزینهٔ متفاوت"}]
    empty = client.get(base + "workflows/meta/", {"entity": entity.code, "status_field": ""})
    assert empty.status_code == 200 and empty.data["statuses"] == []
