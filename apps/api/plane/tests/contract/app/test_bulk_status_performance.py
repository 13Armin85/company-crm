from contextlib import nullcontext
from time import perf_counter
from unittest.mock import patch
import json
import pytest
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from plane.app.services import ticket_batch_context as batch
from plane.app.services.entity_schema import schema_request_cache
from plane.db.models import Issue, IssueAssignee, State
from .test_project_ticket_creation_bulk import org as org, project_for, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_fifty_status_changes_share_schema_and_publish_one_background_batch(org, django_capture_on_commit_callbacks):
    project = project_for(org, "FAST")
    state = State.objects.get(project=project, name="باز")
    issues = [
        Issue.objects.create(workspace=org["workspace"], project=project, state=state, name=f"Batch {i}")
        for i in range(50)
    ]
    IssueAssignee.objects.bulk_create(
        [
            IssueAssignee(workspace=org["workspace"], project=project, issue=issue, assignee=org["employee"])
            for issue in issues
        ]
    )
    path = f"/api/workspaces/{org['workspace'].slug}/tickets/bulk/"
    with (
        patch("plane.bgtasks.issue_activities_task.dispatch_issue_activity_batch.delay") as publish,
        patch("plane.bgtasks.issue_activities_task.issue_activity.delay") as individual,
    ):
        started = perf_counter()
        with django_capture_on_commit_callbacks(execute=True), CaptureQueriesContext(connection) as queries:
            result = client_for(org["employee"]).post(
                path,
                {"ids": [str(issue.id) for issue in issues], "action": "status", "status": "in_progress"},
                format="json",
            )
        assert result.status_code == 200, result.data
        assert result.data["count"] == 50
        assert Issue.objects.filter(pk__in=[issue.id for issue in issues], state__name="در حال انجام").count() == 1
        assert Issue.objects.filter(pk__in=[issue.id for issue in issues], state__semantic_code="queued").count() == 49
        assert publish.call_count == 1 and individual.call_count == 0
        messages = publish.call_args.args[0]
        assert len(messages) == 50 and {m["issue_id"] for m in messages} == {str(issue.id) for issue in issues}
        schema_reads = [q for q in queries if "SELECT" in q["sql"] and "crm_field_definitions" in q["sql"]]
        print(
            "BULK_STATUS_PROFILE="
            + json.dumps(
                {
                    "tickets": 50,
                    "seconds": round(perf_counter() - started, 3),
                    "queries": len(queries),
                    "schema_reads": len(schema_reads),
                    "broker_messages_on_request": publish.call_count,
                }
            )
        )
    assert schema_request_cache.get() is None and batch.activity_batch.get() is None


def test_batch_rollback_sends_nothing_and_always_resets_context(django_capture_on_commit_callbacks):
    with patch("plane.bgtasks.issue_activities_task.dispatch_issue_activity_batch.delay") as publish:
        with django_capture_on_commit_callbacks(execute=True):
            with pytest.raises(RuntimeError), transaction.atomic(), batch.ticket_batch():
                batch.enqueue_issue_activity({"issue_id": "synthetic"})
                raise RuntimeError("rollback")
        publish.assert_not_called()
    assert batch.activity_batch.get() is None and schema_request_cache.get() is None


def test_records_do_not_share_mutable_authorization_cache():
    with batch.ticket_batch():
        cache = schema_request_cache.get()
        cache[("schema", "same-form")] = "definition"
        cache[("roles", "user", "workspace")] = "roles"
        cache[("access", "ticket")] = False
        batch.next_ticket()
        assert set(cache) == {("schema", "same-form"), ("roles", "user", "workspace")}


def test_worker_dispatches_a_group_of_independent_ticket_tasks():
    from plane.bgtasks.issue_activities_task import dispatch_issue_activity_batch

    messages = [{"issue_id": str(i)} for i in range(25)]
    with patch("celery.group") as group:
        group.return_value.apply_async.return_value.id = "batch-result"
        assert dispatch_issue_activity_batch.run(messages) == "batch-result"
        signatures = list(group.call_args.args[0])
        assert len(signatures) == 25
        assert [signature.kwargs for signature in signatures] == messages
    with pytest.raises(ValueError):
        dispatch_issue_activity_batch.run(messages * 3)


def test_twenty_five_tickets_reduce_queries_against_uncached_path(org):
    project = project_for(org, "COMPARE")
    state = State.objects.get(project=project, name="باز")
    issues = [
        Issue.objects.create(workspace=org["workspace"], project=project, state=state, name=f"Compare {i}")
        for i in range(25)
    ]
    IssueAssignee.objects.bulk_create(
        [
            IssueAssignee(workspace=org["workspace"], project=project, issue=issue, assignee=org["employee"])
            for issue in issues
        ]
    )
    samples = {}
    for mode in ("before", "after"):
        started = perf_counter()
        with transaction.atomic(), CaptureQueriesContext(connection) as queries:
            with patch.object(batch, "ticket_batch", nullcontext) if mode == "before" else nullcontext():
                result = client_for(org["employee"]).post(
                    f"/api/workspaces/{org['workspace'].slug}/tickets/bulk/",
                    {"ids": [str(issue.id) for issue in issues], "action": "status", "status": "in_progress"},
                    format="json",
                )
            assert result.status_code == 200, result.data
            transaction.set_rollback(True)
        samples[mode] = {"seconds": round(perf_counter() - started, 3), "queries": len(queries)}
    print("BULK_STATUS_COMPARISON=" + json.dumps(samples))
    assert samples["after"]["queries"] < samples["before"]["queries"]
