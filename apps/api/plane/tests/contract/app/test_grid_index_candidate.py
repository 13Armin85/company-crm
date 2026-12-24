"""Opt-in index investigation on disposable synthetic rows only."""
import json
import os
from time import perf_counter
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from plane.db.models import Issue, IssueAssignee
from .test_ticket_five import org, grant
from .test_flat_work_tables import response

pytestmark=[pytest.mark.django_db,pytest.mark.contract,pytest.mark.skipif(os.environ.get("CRM_RUN_GRID_INDEX")!="1",reason="Opt-in disposable EXPLAIN investigation")]


def test_ordered_partial_index_candidate_preserves_the_authorized_page(org):
    assert connection.vendor=="postgresql" and "test" in connection.settings_dict["NAME"].lower()
    workspace=org["workspace"]
    grant(org["employee"],"Issue.ViewManagedProjects")
    for batch in range(50):
        rows=[Issue(workspace=workspace,sequence_id=batch*2000+i+1,name=f"Synthetic ordered {batch*2000+i}",created_by=org["employee"],assignee=org["employee"],status="todo") for i in range(2000)]
        Issue.objects.bulk_create(rows,batch_size=1000)
        IssueAssignee.objects.bulk_create([IssueAssignee(workspace=workspace,issue=row,assignee=org["employee"]) for row in rows],batch_size=1000)
    with connection.cursor() as cursor:
        cursor.execute('ANALYZE issues');cursor.execute('ANALYZE issue_assignees')
    expected={}
    for variant in ["before","after"]:
        if variant=="after":
            with connection.cursor() as cursor:
                cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')
                cursor.execute('CREATE INDEX crm_grid_candidate_idx ON issues (workspace_id, created_at DESC, id) WHERE deleted_at IS NULL AND NOT is_draft')
                cursor.execute('ANALYZE issues')
        samples=[]
        for actor in ["admin","employee"]:
            started=perf_counter()
            with CaptureQueriesContext(connection) as queries:
                result=response(org,user=actor,view="all" if actor=="admin" else "mine",page=1,page_size=25)
                result.render()
            assert result.status_code==200
            data=(result.data["count"],[row["item"]["id"] for row in result.data["results"]])
            if actor not in expected:expected[actor]=data
            assert data==expected[actor]
            sql=next(q["sql"] for q in queries if q["sql"].startswith("SELECT DISTINCT") and '"issues"' in q["sql"] and "LIMIT 25" in q["sql"])
            with connection.cursor() as cursor:
                cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) "+sql)
                plan=cursor.fetchone()[0][0]
            def compact(node):
                return {key:node[key] for key in ["Node Type","Index Name","Actual Rows","Actual Total Time","Shared Hit Blocks"] if key in node}|{"plans":[compact(child) for child in node.get("Plans",[]) if child.get("Actual Loops",1)>0]}
            samples.append({"actor":actor,"ms":round((perf_counter()-started)*1000,2),"queries":len(queries),"page_plan":compact(plan["Plan"]),"page_execution_ms":plan["Execution Time"]})
        print("GRID_INDEX_CANDIDATE="+json.dumps({"variant":variant,"records":100000,"samples":samples}),flush=True)
