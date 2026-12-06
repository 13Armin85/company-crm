import csv
import io
import json
from copy import deepcopy

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.db.models import EntityRecord, EntityType, FieldDefinition, FormLayout, FormVersion, Issue, IssueAssignee
from .test_ticket_five import org, ticket, client_for, grant
from .test_work_table_values import create_record

pytestmark = [pytest.mark.django_db, pytest.mark.contract]

COLUMNS = [
    {"field": "native:عنوان کار", "title": "عنوان کار"},
    {"field": "native:ایجادکنندهٔ تیکت", "title": "ایجادکنندهٔ تیکت"},
    {"field": "native:تاریخ ایجاد تیکت", "title": "تاریخ ایجاد تیکت"},
]


def export(org, *, user="admin", columns=None, **params):
    return client_for(org[user]).post(f'/api/workspaces/{org["workspace"].slug}/tasks/table/', {
        "export": "csv", "view": "all", "tabs": "unified", "tab": "all",
        "export_columns": json.dumps(columns or COLUMNS), **{key: str(value) for key, value in params.items()},
    }, format="json")


def document(response):
    assert response.status_code == 200, getattr(response, "data", None)
    assert response["Content-Type"].startswith("text/csv")
    raw = b"".join(response.streaming_content)
    assert raw.startswith(b"\xef\xbb\xbf")
    return list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))


def test_export_contains_all_filtered_rows_not_only_the_current_page(org):
    names = [f"CSV work {index}" for index in range(12)]
    for name in names:
        ticket(org, name=name)
    ticket(org, name="Unrelated row")
    page = client_for(org["admin"]).get(f'/api/workspaces/{org["workspace"].slug}/tasks/table/', {
        "tabs": "unified", "tab": "all", "q": "CSV work", "page_size": 10, "page": 2,
    })
    assert len(page.data["results"]) == 2 and page.data["count"] == 12
    rows = document(export(org, q="CSV work", page="2", page_size="10"))
    assert rows[0] == [column["title"] for column in COLUMNS]
    assert [row[0] for row in rows[1:]] == list(reversed(names))
    assert all(len(row) == len(COLUMNS) and row[1] and row[2] for row in rows[1:])


def test_column_titles_order_full_text_and_csv_escaping_are_preserved(org):
    title = 'عنوان فارسی, "نقل قول"\n' + "متن کامل " * 18
    ticket(org, name=title)
    columns = [COLUMNS[2], {"field": "native:عنوان کار", "title": "موضوع تیکت"}, COLUMNS[1]]
    rows = document(export(org, columns=columns))
    assert rows[0] == ["تاریخ ایجاد تیکت", "موضوع تیکت", "ایجادکنندهٔ تیکت"]
    assert rows[1][1] == title
    assert "…" not in rows[1][1]


def test_csv_cells_and_headers_are_protected_from_spreadsheet_formulas(org):
    ticket(org, name='=HYPERLINK("https://example.test")')
    rows = document(export(org, columns=[{"field": "native:عنوان کار", "title": "=عنوان"}]))
    assert rows[0] == ["'=عنوان"]
    assert rows[1][0].startswith("'=HYPERLINK")


def test_export_preserves_server_column_filters_and_global_sort(org):
    for name, priority in [("Work 10", "high"), ("Work 2", "high"), ("Work 1", "low")]:
        ticket(org, name=name, priority=priority)
    rows = document(export(org, column_filters=json.dumps({"priority": ["high"]}), export_sort=json.dumps([{"field": "native:عنوان کار", "direction": "asc"}])))
    assert [row[0] for row in rows[1:]] == ["Work 2", "Work 10"]


def test_export_requires_permission_and_does_not_widen_personal_visibility(org):
    ticket(org, assignee=org["employee"], name="Visible work")
    ticket(org, assignee=org["outsider"], name="Private other work")
    denied = export(org, user="employee")
    assert denied.status_code == 403
    grant(org["employee"], "Export.Data")
    rows = document(export(org, user="employee", view="all"))
    assert [row[0] for row in rows[1:]] == ["Visible work"]


def test_custom_fields_export_full_values_with_record_and_field_policies(org):
    identifier = create_record(org, "Custom export")
    entity = EntityType.objects.get(workspace=org["workspace"], code="ticket", parent__isnull=True)
    field = FieldDefinition.objects.create(workspace=org["workspace"], code="csv_note", title="شرح کامل", kind="rich_text")
    form = FormLayout.objects.get(entity=entity)
    layout = deepcopy(form.published.schema)
    layout["sections"][0]["bindings"].append({"field": field.code})
    form.published = FormVersion.objects.create(layout=form, number=form.published.number + 1, schema=layout)
    form.save()
    record = EntityRecord.objects.get(entity=entity, source_id=identifier)
    record.data = {**record.data, field.code: "<p>" + "توضیح کامل، " * 150 + "</p>"}
    record.save()
    columns = [COLUMNS[0], {"field": "engine:csv_note", "title": field.title}]
    rows = document(export(org, columns=columns))
    assert rows[1][1] == "توضیح کامل، " * 149 + "توضیح کامل،"
    assert "<p>" not in rows[1][1]
    field.config = {"secret": True}
    field.save()
    assert export(org, columns=columns).status_code in (400, 403)


@pytest.mark.parametrize("columns", [[], [{"field": "native:عملیات", "title": "عملیات"}], [{"field": "engine:missing", "title": "Missing"}], [COLUMNS[0], COLUMNS[0]], [{"field": "native:عنوان کار", "title": "bad\nheader"}]])
def test_invalid_or_unreadable_columns_are_rejected(org, columns):
    response = export(org, export_columns=json.dumps(columns))
    assert response.status_code == 400


def test_export_query_count_does_not_grow_per_native_row(org):
    ticket(org, name="Batch 1")
    with CaptureQueriesContext(connection) as single:
        document(export(org, q="Batch"))
    for index in range(2, 8):
        ticket(org, name=f"Batch {index}")
    with CaptureQueriesContext(connection) as several:
        rows = document(export(org, q="Batch"))
    assert len(rows) == 8
    assert len(several) <= len(single) + 4, (len(single), len(several))


def test_reference_columns_export_user_labels_instead_of_identifiers(org):
    identifier = create_record(org, "Assigned export")
    IssueAssignee.objects.create(workspace=org["workspace"], issue_id=identifier, assignee=org["employee"])
    Issue.objects.filter(id=identifier).update(assignee=org["employee"])
    metadata = client_for(org["admin"]).get(f'/api/workspaces/{org["workspace"].slug}/engine/surfaces/ticket/')
    field = next(field for field in metadata.data["table_fields"] if field["kind"] == "user" and field["binding"].get("source") in {"assignee_id", "assignee_ids"})
    rows = document(export(org, columns=[{"field": f"engine:{field['code']}", "title": "گیرنده"}, COLUMNS[0]]))
    assert rows[0] == ["گیرنده", "عنوان کار"]
    assert "employee" in rows[1][0]
    assert str(org["employee"].id) not in rows[1][0]
