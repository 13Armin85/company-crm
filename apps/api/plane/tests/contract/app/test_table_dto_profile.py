"""Read-only table serializer profiling on synthetic fixtures, never a live database."""
from _lsprof import Profiler
import json
from time import perf_counter
import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from plane.db.models import Issue
from plane.app.services.work_table_serialization import serialize_work_rows
from plane.app.services.work_table_dto import ProjectTableSerializer, StandaloneTableSerializer, TablePeople
from plane.app.serializers.personal_work import PersonalIssueSerializer
from plane.app.serializers.workspace_task import WorkspaceTaskSerializer
from plane.db.models import Project, ProjectMember, WorkspaceTask
from .test_ticket_five import ticket
from .test_ticket_five import org
from .test_work_table_optimization import work_rows

pytestmark = [pytest.mark.django_db,pytest.mark.contract]


def test_table_dto_profile_and_constant_query_budget(work_rows):
    rows=list(Issue.objects.filter(workspace=work_rows["workspace"]).order_by("id").only("id")[:100])
    profile=Profiler()
    started=perf_counter()
    with CaptureQueriesContext(connection) as queries:
        profile.enable()
        try:
            result=serialize_work_rows(rows,work_rows["admin"],work_rows["workspace"].slug,{})
        finally:
            profile.disable()
    functions=[{"function":entry.code.co_name,"calls":entry.callcount,"cumulative_ms":round(entry.totaltime*1000,3)} for entry in profile.getstats() if hasattr(entry.code,"co_name") and (entry.code.co_name=="get_assignee_details" or entry.code.co_name in {"to_representation","get_fields","__init__"} and "/rest_framework/" in entry.code.co_filename.replace("\\","/"))]
    functions.sort(key=lambda row:row["cumulative_ms"],reverse=True)
    print("TABLE_DTO_PROFILE="+json.dumps({"rows":100,"ms":round((perf_counter()-started)*1000,2),"queries":len(queries),"functions":functions[:12]}),flush=True)
    assert len(result)==100
    with CaptureQueriesContext(connection) as small:
        serialize_work_rows(rows[:25],work_rows["admin"],work_rows["workspace"].slug,{})
    assert len(queries)<=len(small)+2,"Table serialization grew SQL with row count"


def test_table_dtos_preserve_every_legacy_field_and_value(org):
    workspace=org["workspace"]
    project=Project.objects.create(workspace=workspace,name="DTO project",identifier="DTO")
    ProjectMember.objects.create(workspace=workspace,project=project,member=org["admin"],role=20)
    projected=ticket(org,org["employee"],project=project)
    standalone=ticket(org,org["employee"])
    context={"user_id":org["admin"].pk,"table_people":TablePeople()}
    for model,legacy,optimized,identifier in [(Issue,PersonalIssueSerializer,ProjectTableSerializer,projected.pk),(WorkspaceTask,WorkspaceTaskSerializer,StandaloneTableSerializer,standalone.pk)]:
        rows=list(model.objects.filter(pk=identifier).select_related("created_by__avatar_asset"))
        assert optimized(rows,many=True,context=context).data==legacy(rows,many=True,context={"user_id":org["admin"].pk}).data
    assert len(context["table_people"].values)<=3
