"""Ticket subtype labels, choices, paging and export share the authorized work scope."""

import json

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.app.services.surface_config import configuration
from plane.db.models import IssueType, Issue, SurfaceConfiguration
from .test_ticket_five import org, ticket, client_for
from .test_flat_work_tables import response, ids
from .test_work_table_export import document, export

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_category_label_options_filters_and_export_keep_scope(org):
    workspace = org["workspace"]
    call = IssueType.objects.get(workspace=workspace, name="تماس تلفنی")
    bug = IssueType.objects.get(workspace=workspace, name="خطا")
    own = ticket(org, assignee=org["employee"], type=call)
    ticket(org, assignee=org["outsider"], type=bug)
    ticket(org, assignee=org["employee"])
    result = response(org, user="employee", view="mine")
    data = next(row["item"] for row in result.data["results"] if str(row["item"]["id"]) == str(own.id))
    assert data["ticket_type"] == {"id": str(call.id), "title": call.name}
    options = response(org, user="employee", view="mine", options_for="ticket_type")
    assert {row["id"] for row in options.data["options"]} == {str(call.id), "__empty__"}
    assert bug.name not in str(options.data)
    assert ids(
        response(org, user="employee", view="mine", column_filters=json.dumps({"ticket_type": [str(call.id)]}))
    ) == {str(own.id)}
    assert not ids(
        response(org, user="employee", view="mine", column_filters=json.dumps({"ticket_type": [str(bug.id)]}))
    )
    rows = document(
        export(
            org,
            columns=[{"field": "native:دسته‌بندی تیکت", "title": "دسته‌بندی تیکت"}],
            column_filters=json.dumps({"ticket_type": [str(call.id)]}),
        )
    )
    assert rows == [["دسته‌بندی تیکت"], [call.name]]


def test_category_join_does_not_add_a_query_for_every_work_row(org):
    kind = IssueType.objects.get(workspace=org["workspace"], name="تماس تلفنی")
    for index in range(12):
        ticket(org, type=kind, name=f"call {index}")
    with CaptureQueriesContext(connection) as single:
        one = response(org, page_size=1)
    with CaptureQueriesContext(connection) as page:
        many = response(org, page_size=12)
    assert one.status_code == many.status_code == 200
    assert len(many.data["results"]) == 12
    assert len(page) <= len(single) + 2
    assert all(row["item"]["ticket_type"]["title"] == kind.name for row in many.data["results"])


def test_saved_surface_adds_category_without_writing_preferences(org):
    saved = {"columns": ["native:عنوان کار", "native:پروژه", "native:عملیات"], "fields": []}
    row = SurfaceConfiguration.objects.create(workspace=org["workspace"], code="ticket", definition=saved)
    for code in ("ticket", "task"):
        _, definition = configuration(org["workspace"], code)
        assert definition["columns"][:3] == ["native:عنوان کار", "native:پروژه", "native:دسته‌بندی تیکت"]
    row.refresh_from_db()
    assert row.definition == saved
