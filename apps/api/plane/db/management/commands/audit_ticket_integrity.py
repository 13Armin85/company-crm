"""Read-only ticket audit. Never infer historical work or rewrite organization policy."""

import json
from collections import defaultdict

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction, connection
from django.db.models import Count, F, Q

from plane.db.models import EntityRecord, Issue, IssueAssignee, TicketWorkSession, WorkflowInstance, Workspace
from plane.app.services.ticket_core import clock_open_q
from plane.utils.work_statuses import STATUS_CATEGORIES


def audit(workspace=None):
    issues = Issue.all_objects.all()
    records = EntityRecord.all_objects.filter(entity__adapter__in=["ticket", "task"])
    workflows = WorkflowInstance.objects.filter(entity__adapter__in=["ticket", "task"])
    if workspace:
        issues = issues.filter(workspace=workspace)
        records = records.filter(workspace=workspace)
        workflows = workflows.filter(workspace=workspace)
    active = issues.filter(deleted_at__isnull=True)
    invalid_state = active.filter(project__isnull=False).filter(
        ~Q(state__project_id=F("project_id"))
        | ~Q(state__workspace_id=F("workspace_id"))
        | Q(state__deleted_at__isnull=False)
        | Q(state__isnull=True)
    )
    invalid_scope = active.filter(project__isnull=False).exclude(project__workspace_id=F("workspace_id"))
    valid_ids = issues.values("pk")
    assignments = IssueAssignee.objects.filter(issue_id__in=valid_ids)
    version_mismatch = 0
    native_versions = dict(issues.values_list("id", "revision"))
    for source, revision in records.values_list("source_id", "revision").iterator(chunk_size=1000):
        version_mismatch += bool(source in native_versions and native_versions[source] != revision)
    running = active.filter(clock_open_q(), is_draft=False, archived_at__isnull=True)
    owners = defaultdict(set)
    running_ids = set(running.values_list("pk", flat=True))
    assigned = set()
    for issue_id, user_id, workspace_id in assignments.filter(issue_id__in=running_ids).values_list(
        "issue_id", "assignee_id", "workspace_id"
    ):
        owners[(workspace_id, user_id)].add(issue_id)
        assigned.add(issue_id)
    for issue_id, user_id, workspace_id in (
        running.exclude(pk__in=assigned).exclude(assignee_id=None).values_list("id", "assignee_id", "workspace_id")
    ):
        owners[(workspace_id, user_id)].add(issue_id)
    terminal = Q(project__isnull=False, state__group__in=["completed", "cancelled"]) | Q(
        project__isnull=True, status__in=[code for code, category in STATUS_CATEGORIES.items() if category == "done"]
    )
    sessions = TicketWorkSession.objects.filter(issue_id__in=valid_ids)
    counts = {
        "issues": issues.count(),
        "active_issues": active.count(),
        "invalid_state_scope": invalid_state.count(),
        "invalid_project_scope": invalid_scope.count(),
        "orphan_sidecars": records.exclude(source_id__in=valid_ids).count(),
        "revision_mismatch": version_mismatch,
        "active_sidecar_for_deleted_ticket": records.filter(
            deleted_at__isnull=True, source_id__in=issues.filter(deleted_at__isnull=False).values("pk")
        ).count(),
        "assignment_scope_mismatch": assignments.exclude(workspace_id=F("issue__workspace_id")).count(),
        "multiple_active_tickets_per_person": sum(len(values) > 1 for values in owners.values()),
        "multiple_running_workflows": workflows.filter(status="running")
        .values("workspace_id", "record_id")
        .annotate(n=Count("pk"))
        .filter(n__gt=1)
        .count(),
        "orphan_workflows": workflows.exclude(record_id__in=valid_ids).count(),
        "completed_at_mismatch": active.filter(
            (terminal & Q(completed_at__isnull=True)) | (~terminal & Q(completed_at__isnull=False))
        ).count(),
        "invalid_session_interval": sessions.filter(ends_at__lt=F("starts_at")).count(),
        "open_session_for_stopped_ticket": sessions.filter(ends_at__isnull=True)
        .exclude(issue_id__in=running_ids)
        .count(),
        "duplicate_open_sessions": sessions.filter(ends_at__isnull=True)
        .values("issue_id", "user_id")
        .annotate(n=Count("pk"))
        .filter(n__gt=1)
        .count(),
    }
    from plane.db.models import ProjectMember
    from django.db.models import Exists, OuterRef

    membership = ProjectMember.objects.filter(
        workspace_id=OuterRef("workspace_id"),
        project_id=OuterRef("issue__project_id"),
        member_id=OuterRef("assignee_id"),
        is_active=True,
        role__gte=15,
    )
    counts["assignment_outside_project"] = (
        assignments.filter(issue__project__isnull=False, issue__deleted_at__isnull=True)
        .filter(~Exists(membership))
        .count()
    )
    return {"read_only": True, "dry_run": True, "counts": counts}


class Command(BaseCommand):
    help = "Read-only ticket integrity counts; no data, status or history is changed."

    def add_arguments(self, parser):
        parser.add_argument("--workspace", help="Limit the audit to one workspace slug.")
        parser.add_argument("--fail-on-errors", action="store_true")

    def handle(self, *args, **options):
        workspace = None
        if options["workspace"]:
            try:
                workspace = Workspace.objects.get(slug=options["workspace"])
            except Workspace.DoesNotExist as exc:
                raise CommandError("Workspace does not exist.") from exc
        with transaction.atomic():
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
            result = audit(workspace)
        self.stdout.write(json.dumps(result, sort_keys=True))
        errors = {
            key: value for key, value in result["counts"].items() if key not in {"issues", "active_issues"} and value
        }
        if options["fail_on_errors"] and errors:
            raise CommandError("Integrity findings require review; no data was changed.")
