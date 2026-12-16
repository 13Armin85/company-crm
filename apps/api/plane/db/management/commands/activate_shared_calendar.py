"""Idempotent rollout: preserve past budgets and start working-time accounting today."""

from datetime import datetime, time
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from plane.db.models import Issue, SurfaceConfiguration, Workspace
from plane.app.services import ticket_core as core
from plane.app.services.permission_registry import sync_permission_catalog
from plane.app.services.ticket_clock import refresh_deadlines
from plane.app.services.ticket_work_sessions import reconcile
from plane.app.services.work_calendar import calendar_zone


class Command(BaseCommand):
    help = "Activate shared calendar and convert open clocks without changing historical reports."

    def handle(self, *args, **options):
        now = timezone.now()
        for workspace in Workspace.objects.all():
            with transaction.atomic():
                config, _ = SurfaceConfiguration.objects.get_or_create(workspace=workspace, code="work-calendar")
                if not config.definition.get("shared_from"):
                    config.definition = {
                        **config.definition,
                        "shared_from": now.astimezone(calendar_zone(workspace)).date().isoformat(),
                    }
                    config.save(update_fields=["definition", "updated_at"])
                sync_permission_catalog(workspace)
                boundary = datetime.combine(
                    datetime.fromisoformat(config.definition["shared_from"]).date(),
                    time.min,
                    tzinfo=calendar_zone(workspace),
                )
            converted = seeded = 0
            identifiers = list(
                Issue.objects.filter(workspace=workspace, is_draft=False, target_started_at__isnull=False).values_list(
                    "id", flat=True
                )
            )
            for iid in identifiers:
                with transaction.atomic():
                    issue = (
                        Issue.objects.select_for_update(of=("self",)).select_related("workspace", "state").get(pk=iid)
                    )
                    reconcile(issue, now=now, legacy=True)
                    seeded += 1
                    calendar = dict(issue.target_calendar or {})
                    stopped = datetime.fromisoformat(calendar["stopped_at"]) if calendar.get("stopped_at") else None
                    if core.clock_finished(issue) and stopped and stopped < boundary:
                        continue
                    if calendar.get("shared_policy_v1"):
                        continue
                    before = {
                        "mode": calendar.get("mode"),
                        "target_at": core.iso(issue.target_at, workspace),
                        "anchor_at": core.iso(issue.target_anchor_at, workspace),
                        "anchor_minutes": issue.target_anchor_minutes,
                    }
                    values = {}
                    if calendar.get("mode") == "elapsed" and issue.target_anchor_minutes is not None:
                        if issue.target_anchor_at and issue.target_at:
                            anchor = max(boundary, issue.target_anchor_at)
                            remaining = (issue.target_at - anchor).total_seconds()
                            values.update(target_anchor_at=anchor, target_anchor_minutes=remaining / 60)
                        else:
                            remaining = calendar.get("remaining_seconds", issue.target_anchor_minutes * 60)
                            values["target_anchor_minutes"] = remaining / 60
                        # The storage is whole minutes; retain exact remaining seconds for the paused display.
                        values["target_anchor_minutes"] = int(values["target_anchor_minutes"])
                        calendar["remaining_seconds"] = remaining
                        calendar["anchor_seconds"] = remaining
                    calendar.update(mode="working", shared_policy_v1=True, shared_from=config.definition["shared_from"])
                    values["target_calendar"] = calendar
                    core._store(issue, **values)
                    core.record(
                        issue,
                        None,
                        "ticket.shared_calendar_activated",
                        before=before,
                        after={"mode": "working", "shared_from": config.definition["shared_from"]},
                    )
                    converted += 1
            refresh_deadlines(workspace)
            self.stdout.write(
                f"workspace={workspace.id} clocks_converted={converted} session_candidates={seeded} shared_from={config.definition['shared_from']}"
            )
