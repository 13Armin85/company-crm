"""One-time, auditable rollout of the single active ticket policy."""

import json
from collections import defaultdict
from pathlib import Path
from uuid import uuid4

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from plane.db.models import Issue, IssueAssignee, TicketWorkSession, Workspace
from plane.app.services.ticket_core import clock_open_q, lock_ticket
from plane.app.services.ticket_batch_context import ticket_write
from plane.app.services.ticket_work_sessions import reconcile


def plan(workspace):
    issues = list(
        Issue.objects.filter(workspace=workspace, is_draft=False, archived_at__isnull=True).filter(clock_open_q())
    )
    by_id = {row.pk: row for row in issues}
    owners, assignments = defaultdict(set), set()
    for iid, uid in IssueAssignee.objects.filter(issue_id__in=by_id, assignee__is_active=True).values_list(
        "issue_id", "assignee_id"
    ):
        owners[iid].add(uid)
        assignments.add(iid)
    for issue in issues:
        if issue.pk not in assignments and issue.assignee_id:
            owners[issue.pk].add(issue.assignee_id)
    starts = dict(
        TicketWorkSession.objects.filter(issue_id__in=by_id, ends_at__isnull=True)
        .values("issue_id")
        .annotate(latest=Max("starts_at"))
        .values_list("issue_id", "latest")
    )
    evidence = {row.pk: starts.get(row.pk) or row.target_anchor_at for row in issues}
    # Queueing a multi-recipient ticket affects all its owners; plan connected
    # components together, never make contradictory choices for two people.
    remaining = set(by_id)
    winners, ambiguous, affected = [], [], set()
    while remaining:
        component = {next(iter(remaining))}
        users = set().union(*(owners[iid] for iid in component))
        while True:
            expanded = component | {iid for iid in remaining if owners[iid] & users}
            if expanded == component:
                break
            component = expanded
            users = set().union(*(owners[iid] for iid in component))
        remaining -= component
        if not any(sum(uid in owners[iid] for iid in component) > 1 for uid in users):
            continue
        if any(evidence[iid] is None for iid in component) or len({evidence[iid] for iid in component}) != len(
            component
        ):
            ambiguous.extend(component)
            continue
        occupied = set()
        for iid in sorted(component, key=lambda identifier: evidence[identifier], reverse=True):
            if not (owners[iid] & occupied):
                winners.append(by_id[iid])
                occupied |= owners[iid]
        affected |= component
    return winners, ambiguous, affected


def snapshot(workspace, ids):
    fields = (
        "id",
        "state_id",
        "status",
        "revision",
        "target_started_at",
        "target_anchor_at",
        "target_anchor_minutes",
        "target_at",
        "target_calendar",
    )
    return {
        "issues": list(Issue.objects.filter(workspace=workspace, pk__in=ids).values(*fields)),
        "sessions": list(
            TicketWorkSession.objects.filter(workspace=workspace, issue_id__in=ids).values(
                "id", "issue_id", "user_id", "starts_at", "ends_at"
            )
        ),
    }


class Command(BaseCommand):
    help = "Dry-run by default; queue older active tickets only when start-time evidence is unambiguous."

    def add_arguments(self, parser):
        parser.add_argument("--workspace", required=True)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--journal",
            help="New private journal file; required with --apply. Keep the pre-release database backup for rollback.",
        )

    def handle(self, *args, **options):
        workspace = Workspace.objects.filter(slug=options["workspace"]).first()
        if workspace is None:
            raise CommandError("Workspace does not exist.")
        applying = options["apply"]
        if applying and not options["journal"]:
            raise CommandError("--apply requires --journal and a pre-release database backup.")
        journal = Path(options["journal"]) if applying else None
        if journal and (journal.exists() or not journal.parent.is_dir()):
            raise CommandError("Journal must be a new file in an existing private directory.")
        run_id = str(uuid4())
        with transaction.atomic():
            if applying:
                for iid in (
                    Issue.objects.filter(workspace=workspace)
                    .filter(clock_open_q())
                    .order_by("id")
                    .values_list("pk", flat=True)
                ):
                    lock_ticket(workspace.pk, iid)
            winners, ambiguous, affected = plan(workspace)
            if applying and ambiguous:
                raise CommandError("Ambiguous start history: no tickets were changed. Review the dry-run first.")
            before = snapshot(workspace, affected) if applying else None
            if applying:
                with ticket_write(
                    "system",
                    actor_id=None,
                    job="enforce_single_active_tickets",
                    job_run_id=run_id,
                    single_active_reason="اجرای سیاست تک‌تیکت: کار قدیمی‌تر بر اساس زمان شروع ثبت‌شده به صف منتقل شد.",
                ):
                    for winner in winners:
                        reconcile(winner, now=timezone.now(), activate=True)
                after = snapshot(workspace, affected)
                journal.write_text(
                    json.dumps(
                        {
                            "run_id": run_id,
                            "workspace_id": str(workspace.pk),
                            "phase": "prepared",
                            "before": before,
                            "after": after,
                            "rollback": "Restore the pre-release backup only during maintenance with no newer writes; never delete historical sessions.",
                        },
                        default=str,
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                journal.chmod(0o600)

                def committed():
                    payload = json.loads(journal.read_text(encoding="utf-8"))
                    payload["phase"] = "committed"
                    journal.write_text(json.dumps(payload, indent=2), encoding="utf-8")

                transaction.on_commit(committed)
            queued = len(affected) - len(winners)
        self.stdout.write(
            json.dumps(
                {
                    "dry_run": not applying,
                    "run_id": run_id,
                    "would_queue": queued,
                    "ambiguous_tickets": len(ambiguous),
                    "retained_active": len(winners),
                }
            )
        )
