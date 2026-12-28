"""Ticket invariants through the same model, engine and SQL locks used in production."""

import threading
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db import close_old_connections, connection, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from plane.app.services.entity_records import record_payload, save_record
from plane.app.services.ticket_core import lock_ticket, root_entity
from plane.app.services.workflow_engine import Conflict
from plane.db.models import (
    EntityEvent,
    EntityRecord,
    Issue,
    IssueAssignee,
    Project,
    ProjectMember,
    State,
    TicketWorkSession,
)
from plane.db.models.state import DEFAULT_STATES
from .test_ticket_five import org, ticket, move, at, MON_D  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def project_for(org, identifier="STABILITY"):
    project = Project.objects.create(workspace=org["workspace"], name=identifier, identifier=identifier)
    State.objects.bulk_create([State(project=project, workspace=org["workspace"], **row) for row in DEFAULT_STATES])
    for user in (org["employee"], org["admin"]):
        ProjectMember.objects.create(project=project, workspace=org["workspace"], member=user, role=20)
    return project


def test_second_start_queues_previous_and_closes_only_its_current_session(org):
    start = at(MON_D, 9)
    first = move(ticket(org, org["employee"]), "in_progress", start)
    revision = first.revision
    second = ticket(org, org["employee"])
    second = move(second, "in_progress", start + timedelta(hours=1))
    first.refresh_from_db()
    assert first.status == "queued" and first.revision > revision
    assert second.status == "in_progress"
    assert TicketWorkSession.objects.filter(issue=first, ends_at=start + timedelta(hours=1)).count() == 1
    assert TicketWorkSession.objects.filter(issue=second, ends_at__isnull=True).count() == 1
    event = EntityEvent.objects.get(record_id=first.id, event_type="ticket.status_changed", after="queued")
    assert event.metadata["trigger_ticket_id"] == str(second.pk)
    assert event.metadata["revision_after"] == first.revision
    assert event.metadata["reason"]


def test_rule_crosses_project_and_standalone_and_survives_state_rename(org):
    project = project_for(org)
    doing = State.objects.get(project=project, semantic_code="in_progress")
    queued = State.objects.get(project=project, semantic_code="queued")
    doing.name = "عنوان نمایشی تازه"
    doing.save()
    queued.name = "صف شخصی‌سازی‌شده"
    queued.save()
    first = ticket(org, org["employee"], project=project, state=doing)
    second = move(ticket(org, org["employee"]), "in_progress", timezone.now())
    first.refresh_from_db()
    assert first.state_id == queued.pk and second.status == "in_progress"


def test_missing_queue_rolls_back_whole_second_start(org):
    project = project_for(org)
    first = ticket(
        org, org["employee"], project=project, state=State.objects.get(project=project, semantic_code="in_progress")
    )
    State.objects.filter(project=project, semantic_code="queued").update(semantic_code=None)
    second = ticket(org, org["employee"])
    with pytest.raises(ValidationError), transaction.atomic():
        move(second, "in_progress", timezone.now())
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.state.semantic_code == "in_progress" and second.status == "todo"
    assert not TicketWorkSession.objects.filter(issue=second).exists()


def test_unrelated_edit_and_repeat_save_do_not_steal_active_ticket_or_bump_revision(org):
    first = move(ticket(org, org["employee"]), "in_progress", timezone.now())
    second = move(ticket(org, org["employee"]), "in_progress", timezone.now())
    first.refresh_from_db()
    first.name = "شرح تازه"
    first.save()
    revision = first.revision
    first.save()
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == "queued" and second.status == "in_progress"
    assert first.revision == revision


def test_native_stale_object_is_rejected_without_overwriting_new_status(org):
    issue = ticket(org, org["employee"])
    old = Issue.objects.get(pk=issue.pk)
    issue = move(issue, "in_progress", timezone.now())
    old.name = "ویرایش قدیمی"
    with pytest.raises(Conflict), transaction.atomic():
        old.save()
    issue.refresh_from_db()
    assert issue.status == "in_progress" and issue.name != old.name


def test_engine_revision_matches_native_and_noop_is_idempotent(org):
    issue = ticket(org, org["employee"])
    entity = root_entity(issue.workspace_id)
    row = EntityRecord.objects.filter(entity=entity, source_id=issue.pk).first()
    payload = record_payload(entity, org["employee"], row, issue)
    result = save_record(entity, org["employee"], {"revision": payload["revision"], "values": {}}, identifier=issue.pk)
    assert result["revision"] == payload["revision"] == issue.revision
    issue = move(issue, "in_progress", timezone.now())
    with pytest.raises(Conflict), transaction.atomic():
        save_record(
            entity,
            org["employee"],
            {"revision": payload["revision"], "values": {"ticket_name": "قدیمی"}},
            identifier=issue.pk,
        )
    issue.refresh_from_db()
    assert issue.status == "in_progress"


def test_custom_state_keeps_its_identity(org):
    project = project_for(org)
    state = State.objects.create(project=project, workspace=org["workspace"], name="وضعیت اختصاصی", group="started")
    assert state.semantic_code is None
    issue = ticket(org, org["employee"], project=project, state=state)
    move(ticket(org, org["employee"]), "in_progress", timezone.now())
    issue.refresh_from_db()
    assert issue.state_id == state.pk


@pytest.mark.django_db(transaction=True)
def test_advisory_lock_reports_conflict_and_does_not_block_unrelated_ticket(workspace):
    from uuid import uuid4

    identifier = uuid4()
    held, release = threading.Event(), threading.Event()
    errors = []

    def owner():
        close_old_connections()
        try:
            with transaction.atomic():
                lock_ticket(workspace.pk, identifier)
                held.set()
                if not release.wait(10):
                    raise TimeoutError("Test lock was not released")
        except Exception as exc:
            errors.append(exc)
        finally:
            connection.close()

    thread = threading.Thread(target=owner)
    thread.start()
    try:
        assert held.wait(10)
        with pytest.raises(Conflict), transaction.atomic():
            lock_ticket(workspace.pk, identifier)
        with transaction.atomic():
            lock_ticket(workspace.pk, uuid4())
    finally:
        release.set()
        thread.join(10)
    assert not thread.is_alive() and not errors


@pytest.mark.django_db(transaction=True)
def test_two_connections_starting_work_leave_exactly_one_active_ticket(org):
    issues = [ticket(org, org["employee"]) for _ in range(2)]
    barrier = threading.Barrier(2)
    results = []

    def start(identifier):
        close_old_connections()
        try:
            issue = Issue.objects.get(pk=identifier)
            barrier.wait(timeout=10)
            issue.status = "in_progress"
            issue.save()
            results.append("saved")
        except Conflict:
            results.append("conflict")
        except Exception as exc:
            results.append(type(exc).__name__)
        finally:
            connection.close()

    threads = [threading.Thread(target=start, args=(issue.pk,)) for issue in issues]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(15)
    assert not any(thread.is_alive() for thread in threads)
    assert "saved" in results and set(results) <= {"saved", "conflict"}, results
    assert Issue.objects.filter(pk__in=[issue.pk for issue in issues], status="in_progress").count() == 1
    assert TicketWorkSession.objects.filter(issue__in=issues, ends_at__isnull=True).count() == 1


def test_integrity_audit_is_readonly_and_reports_real_scope_errors(org):
    from plane.db.management.commands.audit_ticket_integrity import audit

    first, second = project_for(org, "FIRST"), project_for(org, "SECOND")
    issue = ticket(org, org["employee"], project=first)
    Issue.objects.filter(pk=issue.pk).update(state=State.objects.get(project=second, semantic_code="todo"))
    revision = issue.revision
    result = audit(org["workspace"])
    assert result["read_only"] and result["dry_run"]
    assert result["counts"]["invalid_state_scope"] == 1
    issue.refresh_from_db()
    assert issue.revision == revision and issue.state.project_id == second.pk


def test_retention_rules_default_off_and_close_only_uses_own_project_state(org):
    from plane.bgtasks.issue_automation_task import close_old_issues

    project = project_for(org)
    assert project.close_in == project.archive_in == 0
    project.close_in = 1
    project.save(update_fields=["close_in"])
    issue = ticket(org, org["employee"], project=project)
    old_revision = issue.revision
    Issue.objects.filter(pk=issue.pk).update(updated_at=timezone.now() - timedelta(days=40))
    result = close_old_issues()
    issue.refresh_from_db()
    assert result["changed"] == 1
    assert issue.state.project_id == project.pk and issue.state.group == "cancelled"
    assert issue.revision > old_revision and issue.completed_at
    assert close_old_issues()["changed"] == 0
    event = EntityEvent.objects.get(record_id=issue.pk, event_type="ticket.auto_close")
    assert event.metadata["source"] == "automation" and event.metadata["job_run_id"]
    assert event.created_by_id is None and event.metadata["reason"]


def test_missing_auto_close_state_reports_failure_and_changes_nothing(org):
    from plane.bgtasks.issue_automation_task import close_old_issues

    project = project_for(org)
    project.close_in = 1
    project.save(update_fields=["close_in"])
    State.objects.filter(project=project, group="cancelled").delete()
    issue = ticket(org, org["employee"], project=project)
    Issue.objects.filter(pk=issue.pk).update(updated_at=timezone.now() - timedelta(days=40))
    before = issue.state_id, issue.revision
    result = close_old_issues()
    issue.refresh_from_db()
    assert result["failed"] == 1 and result["changed"] == 0
    assert (issue.state_id, issue.revision) == before


def test_old_job_rechecks_recent_manual_change(org, monkeypatch):
    from plane.bgtasks import issue_automation_task as jobs

    project = project_for(org)
    project.close_in = 1
    project.save(update_fields=["close_in"])
    issue = ticket(org, org["employee"], project=project)
    Issue.objects.filter(pk=issue.pk).update(updated_at=timezone.now() - timedelta(days=40))
    original, calls = jobs.eligible, []

    def changed_after_enumeration(project, mode, now):
        calls.append(mode)
        if len(calls) == 2:
            fresh = Issue.objects.get(pk=issue.pk)
            fresh.name = "Recent manual edit"
            fresh.save()
        return original(project, mode, now)

    monkeypatch.setattr(jobs, "eligible", changed_after_enumeration)
    assert jobs.close_old_issues()["changed"] == 0
    issue.refresh_from_db()
    assert issue.name == "Recent manual edit" and issue.state.semantic_code == "todo"


def test_stale_soft_delete_job_does_not_delete_restored_root_or_children(org):
    from plane.bgtasks.deletion_task import soft_delete_related_objects

    issue = ticket(org, org["employee"])
    previous_revision = issue.revision
    soft_delete_related_objects("db", "Issue", issue.pk)
    issue.refresh_from_db()
    assert issue.deleted_at is None and issue.revision == previous_revision
    assert IssueAssignee.objects.filter(issue=issue).exists()


def test_soft_delete_task_is_dispatched_only_after_commit(org, django_capture_on_commit_callbacks):
    issue = ticket(org, org["employee"])
    with patch("plane.db.mixins.soft_delete_related_objects.delay") as delayed:
        with django_capture_on_commit_callbacks(execute=True):
            issue.delete()
            assert delayed.call_count == 0
        assert delayed.call_count == 1
        assert delayed.call_args.kwargs["expected_deleted_at"] == issue.deleted_at.isoformat()


def test_purge_guard_retains_active_children_and_history(org):
    from django.db.models.deletion import Collector
    from plane.bgtasks.deletion_task import _purge_is_safe

    issue = ticket(org, org["employee"])
    Issue.all_objects.filter(pk=issue.pk).update(deleted_at=timezone.now() - timedelta(days=40))
    issue.refresh_from_db()
    collector = Collector(using="default")
    collector.collect([issue])
    assert not _purge_is_safe(collector)


def test_note_and_attachment_changes_share_ticket_revision_but_repeated_save_does_not(org):
    from plane.db.models import IssueComment, FileAsset

    issue = ticket(org, org["employee"])
    before = issue.revision
    note = IssueComment.objects.create(
        workspace=org["workspace"], issue=issue, actor=org["employee"], comment_html="<p>First</p>"
    )
    issue.refresh_from_db()
    assert issue.revision == before + 1
    note.save()
    issue.refresh_from_db()
    assert issue.revision == before + 1
    note.comment_html = "<p>Second</p>"
    note.save()
    asset = FileAsset.objects.create(
        workspace=org["workspace"],
        issue=issue,
        entity_type="ISSUE_ATTACHMENT",
        asset="synthetic-test",
        is_uploaded=True,
    )
    issue.refresh_from_db()
    assert issue.revision == before + 3
    revision = issue.revision
    asset.save()
    issue.refresh_from_db()
    assert issue.revision == revision
    asset.is_deleted = True
    asset.save()
    issue.refresh_from_db()
    assert issue.revision == revision + 1


def test_unknown_standalone_status_is_not_presented_as_todo_or_done(org):
    from plane.app.services.ticket_core import category_of, category_expression

    issue = ticket(org, status="custom_status")
    assert category_of(issue) == "unknown"
    assert (
        Issue.objects.filter(pk=issue.pk)
        .annotate(category=category_expression())
        .values_list("category", flat=True)
        .get()
        == "unknown"
    )


def test_rollout_command_is_dry_run_then_applies_with_private_journal(org, tmp_path):
    from io import StringIO
    from django.core.management import call_command

    first = move(ticket(org, org["employee"]), "in_progress", at(MON_D, 9))
    second = ticket(org, org["employee"])
    # Simulate the legacy data without running the new lifecycle invariant.
    Issue.objects.filter(pk=second.pk).update(status="in_progress")
    TicketWorkSession.objects.create(
        workspace=org["workspace"], issue=second, user=org["employee"], starts_at=at(MON_D, 10)
    )
    output = StringIO()
    call_command("enforce_single_active_tickets", workspace=org["workspace"].slug, stdout=output)
    assert '"would_queue": 1' in output.getvalue()
    assert Issue.objects.filter(pk__in=[first.pk, second.pk], status="in_progress").count() == 2
    journal = tmp_path / "rollout.json"
    call_command(
        "enforce_single_active_tickets",
        workspace=org["workspace"].slug,
        apply=True,
        journal=str(journal),
        stdout=StringIO(),
    )
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == "queued" and second.status == "in_progress"
    import json

    recorded = json.loads(journal.read_text(encoding="utf-8"))
    assert len(recorded["before"]["issues"]) == len(recorded["after"]["issues"]) == 2
    assert EntityEvent.objects.filter(record_id=first.pk, metadata__job_run_id=recorded["run_id"]).exists()
