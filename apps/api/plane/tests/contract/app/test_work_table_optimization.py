"""Synthetic work-table budgets and exact response equivalence; no live data."""

import json
from time import perf_counter

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from plane.db.models import Issue, IssueAssignee, IssueType
from .test_ticket_five import org, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_history_projection_runs_only_after_the_authorized_page_is_selected(work_rows):
    client = client_for(work_rows["employee"])
    with CaptureQueriesContext(connection) as queries:
        response = client.get(
            f"/api/workspaces/{work_rows['workspace'].slug}/tasks/table/",
            {"view": "mine", "tabs": "unified", "include_counts": "false", "page": 1, "page_size": 25},
        )
    assert response.status_code == 200 and len(response.data["results"]) == 25
    page_queries = [
        q["sql"]
        for q in queries
        if q["sql"].startswith("SELECT DISTINCT") and '"issues"' in q["sql"] and "LIMIT 25" in q["sql"]
    ]
    assert page_queries
    assert all("EXISTS" not in sql.split(" FROM ", 1)[0] for sql in page_queries)


@pytest.fixture
def work_rows(org):
    workspace = org["workspace"]
    kind = IssueType.objects.create(workspace=workspace, name="Synthetic type", target_minutes=510)
    actors = [org[key] for key in ["employee", "manager", "upper", "admin"]]
    rows = [
        Issue(
            workspace=workspace,
            name=f"Synthetic ticket {index}",
            sequence_id=index + 1,
            created_by=actors[index % len(actors)],
            type=kind,
            status="todo",
            assignee=org["employee"] if index % 3 else org["colleague"],
        )
        for index in range(1000)
    ]
    Issue.objects.bulk_create(rows, batch_size=500)
    IssueAssignee.objects.bulk_create(
        [IssueAssignee(workspace=workspace, issue=row, assignee_id=row.assignee_id) for row in rows]
    )
    return org


@pytest.mark.parametrize("actor", ["admin", "upper", "manager", "employee"])
@pytest.mark.parametrize("view", ["all", "mine"])
def test_work_table_profile_and_page_size_query_budget(work_rows, actor, view):
    client = client_for(work_rows[actor])
    url = f"/api/workspaces/{work_rows['workspace'].slug}/tasks/table/"
    samples = []
    for size in [10, 25, 50, 100]:
        started = perf_counter()
        with CaptureQueriesContext(connection) as queries:
            response = client.get(
                url, {"view": view, "tabs": "unified", "include_counts": "false", "page": 1, "page_size": size}
            )
            response.render()
        assert response.status_code == 200, response.data
        assert len(response.data["results"]) == min(size, response.data["count"])
        samples.append((size, len(queries), round((perf_counter() - started) * 1000, 2), len(response.content)))
    print("WORK_TABLE_PROFILE=" + json.dumps({"actor": actor, "view": view, "samples": samples}), flush=True)
    assert samples[-1][1] <= samples[0][1] + 2, "Query count must not grow with page rows"


def test_preloaded_deadline_rows_match_the_standalone_projection(work_rows):
    from django.utils import timezone
    from plane.app.services.ticket_core import deadline_badges

    workspace = work_rows["workspace"]
    rows = list(Issue.objects.filter(workspace=workspace).select_related("workspace", "state", "type")[:25])
    now = timezone.now()
    expected = deadline_badges([row.id for row in rows], workspace, now)
    with CaptureQueriesContext(connection) as queries:
        actual = deadline_badges([row.id for row in rows], workspace, now, rows=rows)
    assert actual == expected
    assert not queries, "Unstarted preloaded rows need no further deadline queries"


@pytest.mark.parametrize("actor", ["admin", "upper", "manager", "employee", "colleague", "outsider"])
def test_personal_visibility_matches_the_original_authorized_intersection(org, actor):
    from plane.app.services.task_visibility import visible_issues, personal_issue_q
    from plane.db.models import IssueActivity, Notification, Project, ProjectMember, State
    from .test_ticket_five import ticket

    workspace, user = org["workspace"], org[actor]
    current = ticket(org, user)
    historical = ticket(org, user)
    IssueAssignee.objects.filter(issue=historical).delete()
    activity = ticket(org, org["outsider"])
    IssueActivity.objects.create(workspace=workspace, issue=activity, field="assignees", old_identifier=user.pk)
    notice = ticket(org, org["outsider"])
    Notification.objects.create(
        workspace=workspace,
        receiver=user,
        entity_name="workspace_task",
        sender="crm:workspace_task",
        entity_identifier=notice.pk,
        title="Synthetic history",
        data={"issue_activity": {"field": "assignees", "new_identifier": str(user.pk)}},
    )
    project = Project.objects.create(workspace=workspace, name="Synthetic boundary", identifier="BOUND")
    ProjectMember.objects.create(workspace=workspace, project=project, member=org["outsider"])
    state = State.objects.create(workspace=workspace, project=project, name="باز", group="unstarted")
    ticket(org, user, project=project, state=state)
    rows = Issue.objects.filter(workspace=workspace).order_by("-created_at", "id")
    expected = list(
        visible_issues(rows, user, workspace.slug)
        .filter(personal_issue_q(user, workspace))
        .values_list("id", flat=True)
    )
    actual = list(visible_issues(rows, user, workspace.slug, personal_only=True).values_list("id", flat=True))
    assert actual == expected and current.pk in actual


def test_imported_record_numbers_cannot_block_finance_ticket_creation(org):
    from plane.db.models import EntityRecord, EntityType, SystemIdentifierCounter
    from plane.app.services.entity_identifiers import format_record_number

    workspace = org["workspace"]
    entity = EntityType.objects.get(workspace=workspace, code="ticket", parent__isnull=True)
    original = EntityRecord.objects.create(workspace=workspace, entity=entity, number=format_record_number(entity, 1))
    historical = EntityRecord.objects.create(
        workspace=workspace, entity=entity, number=format_record_number(entity, 25)
    )
    historical.delete()
    SystemIdentifierCounter.objects.update_or_create(key=f"entity:{entity.id}", defaults={"value": 0})
    constraints = []

    def inspect(execute, sql, params, many, context):
        from django.db import IntegrityError

        try:
            return execute(sql, params, many, context)
        except IntegrityError as error:
            constraints.append(error.__cause__.diag.constraint_name)
            raise

    with connection.execute_wrapper(inspect):
        response = client_for(org["employee"]).post(
            f"/api/workspaces/{workspace.slug}/engine/entities/ticket/records/",
            {
                "values": {
                    "title": "Finance creation after imported numbering",
                    "ticket_assignees": [str(org["manager"].pk)],
                }
            },
            format="json",
        )
    assert response.status_code == 201, (response.data, constraints)
    row = EntityRecord.objects.get(entity=entity, source_id=response.data["id"])
    assert row.number == format_record_number(entity, 26)
    original.refresh_from_db()
    assert original.number == format_record_number(entity, 1)


def test_imported_numbered_column_values_preserve_old_allocations(org):
    from plane.app.services.entity_numbering import assign_numbers, counter_key
    from plane.db.models import (
        EntityType,
        EntityRecord,
        EntityNumberingRule,
        EntityNumberValue,
        FieldDefinition,
        SystemIdentifierCounter,
    )

    workspace = org["workspace"]
    entity = EntityType.objects.get(workspace=workspace, code="ticket", parent__isnull=True)
    field = FieldDefinition.objects.create(
        workspace=workspace, code="finance_reserved", title="Reserved number", kind="short_text"
    )
    rule = EntityNumberingRule.objects.create(entity=entity, field=field, prefix="FIN-", padding=4)
    old = [
        EntityRecord.objects.create(workspace=workspace, entity=entity, number=f"IMPORTED-{index}")
        for index in range(3)
    ]
    EntityNumberValue.objects.create(rule=rule, record=old[0], value="FIN-0001")
    reserved = EntityNumberValue.objects.create(rule=rule, record=old[1], value="FIN-0025")
    reserved.delete()
    SystemIdentifierCounter.objects.update_or_create(key=counter_key(rule), defaults={"value": 0})
    assign_numbers(old[2])
    assert EntityNumberValue.objects.get(rule=rule, record=old[2]).value == "FIN-0026"
    assert EntityNumberValue.all_objects.get(pk=reserved.pk).value == "FIN-0025"
