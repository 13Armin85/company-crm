"""Exact work-table identity, ordering and duplication guarantees."""
import json
import os
from time import perf_counter
from unittest.mock import patch

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.app.services.work_table_query import unique_work_rows
from plane.db.models import Issue, IssueAssignee
from .test_ticket_five import org, ticket, grant
from .test_flat_work_tables import response

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_unique_projection_preserves_rows_order_and_original_query(org):
    records = [ticket(org, org["employee"]) for _ in range(3)]
    rows = Issue.objects.filter(pk__in=[row.pk for row in records]).distinct().order_by("-created_at", "id")
    optimized = unique_work_rows(rows)
    assert rows.query.distinct and not optimized.query.distinct
    assert list(rows.values()) == list(optimized.values())
    assert rows.count() == optimized.count()
    assert unique_work_rows(optimized) is optimized


def test_reverse_join_and_sliced_or_distinct_on_queries_keep_deduplication(org):
    row = ticket(org, org["employee"])
    IssueAssignee.objects.get_or_create(workspace=org["workspace"], issue=row, assignee=org["manager"])
    rows = Issue.objects.filter(issue_assignee__assignee__in=[org["employee"], org["manager"]]).distinct()
    assert unique_work_rows(rows) is rows
    assert list(rows.values_list("pk", flat=True)) == [row.pk]
    sliced = rows[:1]
    assert unique_work_rows(sliced) is sliced
    distinct_on = Issue.objects.order_by("pk").distinct("pk")
    assert unique_work_rows(distinct_on) is distinct_on


@pytest.mark.skipif(os.environ.get("CRM_RUN_PAGE_PLAN") != "1", reason="Opt-in disposable 100k page profile")
def test_page_plan_before_after_with_exact_payloads(org):
    assert connection.vendor == "postgresql" and "test" in connection.settings_dict["NAME"].lower()
    for key in ["employee", "manager"]:
        grant(org[key], "Issue.ViewManagedProjects")
    size = int(os.environ.get("CRM_PAGE_PLAN_ROWS", "100000"))
    for start in range(0, size, 2000):
        rows = [Issue(workspace=org["workspace"], sequence_id=i+1, name=f"Synthetic page {i}",
                      created_by=org["employee"], assignee=org["employee"], status="todo")
                for i in range(start, min(start+2000, size))]
        Issue.objects.bulk_create(rows, batch_size=1000)
        IssueAssignee.objects.bulk_create([IssueAssignee(workspace=org["workspace"], issue=row, assignee=org["employee"])
                                          for row in rows], batch_size=1000)
    # Bulk inserts are uncommitted; autovacuum cannot analyze them for this test.
    # Give the planner real cardinalities rather than stale fixture statistics.
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute("ANALYZE issues")
        cursor.execute("ANALYZE issue_assignees")
    expected = {}
    for variant in ["before", "after", "after_index"]:
        if variant == "after_index":
            with connection.cursor() as cursor:
                cursor.execute('CREATE INDEX crm_work_page_candidate ON issues (workspace_id, created_at DESC, id) WHERE deleted_at IS NULL AND NOT is_draft')
                cursor.execute("ANALYZE issues")
        samples = []
        from plane.app.views.workspace import task_table
        with patch.object(task_table, "unique_work_rows", (lambda rows: rows) if variant == "before" else unique_work_rows):
            for actor in ["admin", "employee", "manager"]:
                for view in ["all", "mine"]:
                    started = perf_counter()
                    with CaptureQueriesContext(connection) as queries:
                        result = response(org, user=actor, view=view, page=1, page_size=25)
                        result.render()
                    request_ms = (perf_counter()-started)*1000
                    assert result.status_code == 200
                    payload = json.dumps(result.data, sort_keys=True, default=str)
                    if variant == "before": expected[actor,view] = payload
                    else: assert payload == expected[actor,view]
                    sql = next(q["sql"] for q in queries if q["sql"].startswith("SELECT")
                               and '"issues"' in q["sql"] and "LIMIT 25" in q["sql"] and 'ORDER BY "issues"."created_at" DESC' in q["sql"])
                    with connection.cursor() as cursor:
                        cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql)
                        plan = cursor.fetchone()[0][0]
                    def compact(node):
                        return {key:node[key] for key in ["Node Type","Index Name","Actual Rows","Actual Loops","Actual Total Time","Shared Hit Blocks"] if key in node} | {"Plans":[compact(child) for child in node.get("Plans",[])]}
                    samples.append({"actor":actor,"view":view,"request_ms":round(request_ms,2),
                                    "queries":len(queries),"page_execution_ms":plan["Execution Time"],"plan":compact(plan["Plan"])})
        print("WORK_PAGE_PLAN="+json.dumps({"variant":variant,"records":size,"samples":samples}),flush=True)
