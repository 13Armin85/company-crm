"""Request-local authorization reuse and bounded work-table reference choices."""

import json
import os
from io import StringIO
from copy import deepcopy

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.core.management import call_command

from plane.app.services.entity_records import permission
from plane.app.services.entity_schema import schema_request_cache
from plane.db.models import WorkspaceMember
from .test_ticket_five import client_for, org as org
from .test_entity_engine import make_entity

pytestmark = [pytest.mark.django_db, pytest.mark.contract]
BASELINE = os.environ.get("PERF_BASELINE") == "1"


def test_repeated_page_permission_checks_do_not_repeat_database_work(org):
    engine = (org["workspace"], org["admin"], client_for(org["admin"]))
    entity, _ = make_entity(engine, code="request-budget")
    token = schema_request_cache.set({})
    try:
        with CaptureQueriesContext(connection) as first:
            expected = permission(entity, org["employee"], "view")
        with CaptureQueriesContext(connection) as repeated:
            for _ in range(25):
                assert permission(entity, org["employee"], "view") == expected
        print("PAGE_PERMISSION_QUERIES", len(first), len(repeated))
        if not BASELINE:
            assert len(repeated) == 0
    finally:
        schema_request_cache.reset(token)


def test_managed_people_are_reused_only_inside_a_read_request(org):
    from unittest.mock import patch
    from plane.app.services import leave_requests
    from plane.db.models import OrganizationUnitMember

    token = schema_request_cache.set({})
    try:
        expected = leave_requests.managed_user_ids(org['manager'],org['workspace'])
        with patch.object(leave_requests,'management_relation',wraps=leave_requests.management_relation) as relation:
            reused = leave_requests.managed_user_ids(org['manager'],org['workspace'])
            assert reused == expected
            reused.clear()
            assert leave_requests.managed_user_ids(org['manager'],org['workspace']) == expected
            relation.assert_not_called()
    finally:
        schema_request_cache.reset(token)
    OrganizationUnitMember.objects.filter(unit=org['team'],user=org['employee']).update(is_active=False)
    assert org['employee'].pk not in leave_requests.managed_user_ids(org['manager'],org['workspace'])


def test_record_page_query_count_does_not_grow_with_each_row(org):
    from plane.db.models import EntityRecord

    engine = (org["workspace"], org["admin"], client_for(org["admin"]))
    entity, _ = make_entity(engine, code="record-page-budget")
    EntityRecord.objects.bulk_create(
        [
            EntityRecord(
                workspace=org["workspace"],
                entity=entity,
                number=f"PERF-{index}",
                data={"title": f"Local performance record {index}"},
                created_by=org["admin"],
            )
            for index in range(25)
        ]
    )
    url = f"/api/workspaces/{org['workspace'].slug}/engine/entities/{entity.code}/records/"
    client = engine[2]
    with CaptureQueriesContext(connection) as one_queries:
        one = client.get(url, {"page": 1, "page_size": 1})
    with CaptureQueriesContext(connection) as page_queries:
        many = client.get(url, {"page": 1, "page_size": 25})
    assert one.status_code == many.status_code == 200
    assert len(one.data["results"]) == 1 and len(many.data["results"]) == 25
    assert many.data["count"] == 25
    print("RECORD_PAGE_QUERIES", len(one_queries), len(page_queries))
    if not BASELINE:
        assert len(page_queries) <= len(one_queries) + 2


def test_engine_receiver_filter_displays_names_and_keeps_opaque_filter_tokens(org):
    recipient = org["colleague"]
    recipient.first_name, recipient.last_name = "سارا", "آزمایشی"
    recipient.save()
    client = client_for(org["admin"])
    prefix = f"/api/workspaces/{org['workspace'].slug}/"
    created = client.post(
        prefix + "engine/entities/ticket/records/",
        {
            "values": {"title": "Named receiver option", "ticket_assignees": [str(recipient.pk)]},
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    with CaptureQueriesContext(connection) as queries:
        options = client.get(
            prefix + "tasks/table/", {"view": "all", "tabs": "unified", "options_for": "engine:ticket_assignees"}
        )
    assert options.status_code == 200, options.data
    print("ENGINE_FILTER_QUERIES", len(queries), "LABEL", options.data["options"][0]["label"])
    if BASELINE:
        return
    choice = next(option for option in options.data["options"] if "سارا" in option["label"])
    assert str(recipient.pk) not in choice["label"]
    filtered = client.get(
        prefix + "tasks/table/",
        {
            "view": "all",
            "tabs": "unified",
            "column_filters": '{"engine:ticket_assignees":["' + choice["id"] + '"]}',
        },
    )
    assert filtered.status_code == 200 and str(created.data["id"]) in {
        str(row["item"]["id"]) for row in filtered.data["results"]
    }
    searched = client.get(
        prefix + "tasks/table/",
        {"view": "all", "tabs": "unified", "options_for": "engine:ticket_assignees", "options_q": "سارا"},
    )
    assert searched.status_code == 200 and searched.data["options"] == [choice]


def test_authorization_reuse_does_not_survive_the_request_or_hide_revocation(org):
    engine = (org["workspace"], org["admin"], client_for(org["admin"]))
    entity, _ = make_entity(engine, code="request-revocation")
    assert permission(entity, org["employee"], "view")
    WorkspaceMember.objects.filter(workspace=org["workspace"], member=org["employee"]).update(is_active=False)
    assert not permission(entity, org["employee"], "view")


def test_custom_page_existence_is_reused_only_inside_one_read_request(org):
    from plane.app.services.access_control import has_permission

    engine = (org["workspace"], org["admin"], client_for(org["admin"]))
    entity, _ = make_entity(engine, code="page-probe-budget")
    code = f"Page.{entity.code}.View"
    token = schema_request_cache.set({})
    try:
        expected = has_permission(org["employee"], org["workspace"], code)
        with CaptureQueriesContext(connection) as repeated:
            for _ in range(25):
                assert has_permission(org["employee"], org["workspace"], code) == expected
        assert len(repeated) == 0
    finally:
        schema_request_cache.reset(token)
    entity.is_active = False
    entity.save()
    assert not has_permission(org["admin"], org["workspace"], code)


def test_sql_user_labels_match_reference_names_and_hide_machine_identifiers(org):
    from plane.app.services.user_labels import user_label, user_label_expression
    from plane.db.models import User

    person = org["colleague"]
    person.first_name, person.last_name = "", ""
    person.display_name = str(person.pk)
    person.username = "123456"
    person.save()
    assert User.objects.filter(pk=person.pk).annotate(label=user_label_expression()).values_list(
        "label", flat=True
    ).get() == user_label(person)
    person.first_name, person.last_name = "سارا", "آزمایشی"
    person.save()
    assert (
        User.objects.filter(pk=person.pk).annotate(label=user_label_expression()).values_list("label", flat=True).get()
        == "سارا آزمایشی"
    )


def test_database_health_is_bounded_and_only_reads_statistics(org):
    output = StringIO()
    with CaptureQueriesContext(connection) as queries:
        call_command("database_health", limit=3, stdout=output)
    payload = json.loads(output.getvalue())
    assert payload["database"]["bytes"] > 0
    assert 0 < len(payload["tables"]) <= 3
    assert 0 < len(payload["indexes"]) <= 3
    assert len(queries) == 3
    assert all(query["sql"].lstrip().upper().startswith("SELECT") for query in queries)


@pytest.mark.parametrize("kind", ["user", "role", "unit"])
def test_configured_reference_filter_names_for_single_and_multiple_values(org, kind):
    from plane.db.models import EntityType, FieldDefinition, FormLayout, FormVersion, OrganizationRole, OrganizationUnit

    workspace = org["workspace"]
    if kind == "user":
        reference, label = org["colleague"], "colleague"
    elif kind == "role":
        reference = OrganizationRole.objects.create(workspace=workspace, name="Named reviewer role")
        label = reference.name
    else:
        reference = OrganizationUnit.objects.create(workspace=workspace, title="Named review unit")
        label = reference.title
    entity = EntityType.objects.get(workspace=workspace, code="ticket", parent__isnull=True)
    form = FormLayout.objects.get(entity=entity)
    layout = deepcopy(form.published.schema)
    values = {"title": "Configured reference"}
    for multiple in (False, True):
        field = FieldDefinition.objects.create(
            workspace=workspace,
            code=f"filter_{kind}_{int(multiple)}",
            title="Review reference",
            kind=kind,
            config={"multiple": multiple},
        )
        layout["sections"][0]["bindings"].append({"field": field.code})
        values[field.code] = [str(reference.pk)] if multiple else str(reference.pk)
    form.published = FormVersion.objects.create(layout=form, number=form.published.number + 1, schema=layout)
    form.save()
    client = client_for(org["admin"])
    prefix = f"/api/workspaces/{workspace.slug}/"
    created = client.post(prefix + "engine/entities/ticket/records/", {"values": values}, format="json")
    assert created.status_code == 201, created.data
    for multiple in (False, True):
        field = f"engine:filter_{kind}_{int(multiple)}"
        result = client.get(
            prefix + "tasks/table/", {"options_for": field, "view": "all", "tabs": "unified", "include_counts": "false"}
        )
        assert result.status_code == 200, result.data
        assert [option["label"] for option in result.data["options"]] == [label]
        selected = result.data["options"][0]["id"]
        filtered = client.get(
            prefix + "tasks/table/",
            {
                "column_filters": json.dumps({field: [selected]}),
                "view": "all",
                "tabs": "unified",
                "include_counts": "false",
            },
        )
        assert filtered.status_code == 200 and str(created.data["id"]) in {
            str(row["item"]["id"]) for row in filtered.data["results"]
        }
