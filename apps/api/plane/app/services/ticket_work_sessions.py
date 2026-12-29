"""Persist actual in-progress/assignment boundaries; never infer work from audit actions."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from django.db import transaction
from django.db.models import Q, Exists, OuterRef, Subquery
from django.utils import timezone
from plane.db.models import Issue, IssueAssignee, TicketWorkSession, State, User
from .work_calendar import calendar_zone
from .work_time import available_windows, seconds_in


@transaction.atomic
def reconcile(issue, now=None, legacy=False, activate=False):
    from .ticket_core import clock_running, clock_open_q, lock_ticket

    now = now or timezone.now()
    lock_ticket(issue.workspace_id, issue.pk)
    # Serialize concurrent status/referral writes for one ticket.
    # post_save also runs after soft deletion; the normal manager hides that row.
    issue = Issue.all_objects.select_for_update(of=("self",)).select_related("state", "workspace").get(pk=issue.pk)
    if issue.deleted_at:
        now = min(now, issue.deleted_at)
    users = set(
        IssueAssignee.objects.filter(issue=issue, assignee__is_active=True).values_list("assignee_id", flat=True)
    )
    if not users and issue.assignee_id and User.objects.filter(pk=issue.assignee_id, is_active=True).exists():
        users = {issue.assignee_id}
    if issue.deleted_at or issue.is_draft or issue.archived_at or not clock_running(issue):
        users = set()
    if activate and users:
        from django.db import connection
        from rest_framework.exceptions import ValidationError
        from .workflow_engine import Conflict
        from .ticket_batch_context import ticket_write, ticket_write_metadata

        # A non-blocking lock also works for legacy callers that already own an
        # issue row: no transaction waits on another user's lock while holding it.
        for uid in sorted(users, key=str):
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))",
                    [f"crm-active-work:{issue.workspace_id}:{uid}"],
                )
                if not cursor.fetchone()[0]:
                    raise Conflict("کار در حال انجام این فرد هم‌زمان تغییر می‌کند؛ دوباره نسخهٔ جدید را دریافت کنید.")
        assigned = IssueAssignee.objects.filter(issue_id=OuterRef("pk"))
        owned = assigned.filter(assignee_id__in=users)
        conflicts = (
            Issue.objects.filter(
                clock_open_q(), workspace_id=issue.workspace_id, is_draft=False, archived_at__isnull=True
            )
            .exclude(pk=issue.pk)
            .filter(Q(Exists(owned)) | (~Q(Exists(assigned)) & Q(assignee_id__in=users)))
            .order_by("id")
        )
        for identifier in list(conflicts.values_list("id", flat=True)):
            lock_ticket(issue.workspace_id, identifier)
            previous = (
                conflicts.select_for_update(of=("self",))
                .select_related("state", "workspace")
                .filter(pk=identifier)
                .first()
            )
            if previous is None or not clock_running(previous):
                continue
            if previous.project_id:
                queued = (
                    State.objects.filter(
                        workspace_id=previous.workspace_id, project_id=previous.project_id, semantic_code="queued"
                    )
                    .order_by("sequence", "id")
                    .first()
                )
                if queued is None:
                    queued = State.objects.filter(
                        workspace_id=previous.workspace_id, project_id=previous.project_id,
                        group="backlog", name__iexact="Backlog", semantic_code__isnull=True,
                    ).order_by("sequence", "id").first()
                if queued is None:
                    raise ValidationError(
                        {"status": "برای پروژهٔ تیکت قبلی، وضعیت «در صف انجام» با معنای معتبر تعریف نشده است."}
                    )
                previous.state = queued
                changed = "state"
            else:
                previous.status = "queued"
                changed = "status"
            previous.updated_by_id = issue.updated_by_id or issue.created_by_id
            context = ticket_write_metadata.get() or {}
            with ticket_write(
                "system",
                trigger_source=context.get("source", "system"),
                trigger_ticket_id=str(issue.pk),
                reason=context.get("single_active_reason")
                or "با شروع تیکت جدید، کار قبلی این فرد به صف انجام منتقل شد.",
            ):
                previous.save(update_fields=[changed, "updated_by", "updated_at"])
    opened = list(TicketWorkSession.objects.select_for_update().filter(issue=issue, ends_at__isnull=True))
    keep = {row.user_id for row in opened if row.user_id in users}
    for row in opened:
        if row.user_id not in users:
            row.ends_at = max(row.starts_at, now)
            row.save(update_fields=["ends_at", "updated_at"])
    for uid in users - keep:
        start = now
        if legacy:
            calendar = issue.target_calendar or {}
            anchor = issue.target_anchor_at or (issue.target_started_at if not calendar.get("paused_seconds") else None)
            assigned = (
                IssueAssignee.objects.filter(issue=issue, assignee_id=uid)
                .order_by("created_at")
                .values_list("created_at", flat=True)
                .first()
            )
            if anchor and assigned:
                start = min(now, max(anchor, assigned))
        TicketWorkSession.objects.create(
            workspace=issue.workspace,
            issue=issue,
            user_id=uid,
            starts_at=start,
            source="legacy_anchor" if legacy else "status",
        )
    from .ticket_clock import reassigned

    if not issue.deleted_at:
        reassigned(issue, now)


def day_seconds(workspace, user, day, issue_ids=None, now=None):
    now = now or timezone.now()
    zone = calendar_zone(workspace)
    start = datetime.combine(day, time.min, tzinfo=zone)
    end = min(start + timedelta(days=1), now)
    if end <= start:
        return {}
    periods = defaultdict(list)
    rows = TicketWorkSession.objects.filter(workspace=workspace, user=user, starts_at__lt=end, issue__recorded_work={}).filter(
        Q(ends_at__isnull=True) | Q(ends_at__gt=start)
    )
    if issue_ids is not None:
        rows = rows.filter(issue_id__in=issue_ids)
    for row in rows:
        periods[row.issue_id].append((max(row.starts_at, start), min(row.ends_at or now, end)))
    # A legacy running ticket can prove its latest uninterrupted assignment.
    # Unknown earlier pauses are never spread across days or guessed.
    from .ticket_core import clock_open_q

    assignment = IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee=user).order_by("created_at")
    measured = TicketWorkSession.objects.filter(issue_id=OuterRef("pk"), user=user)
    legacy = (
        Issue.objects.filter(workspace=workspace, is_draft=False, target_started_at__lt=end, recorded_work={})
        .filter(clock_open_q() | Q(target_calendar__stopped_at__gte=(start - timedelta(days=1)).isoformat()))
        .annotate(
            _assigned_at=Subquery(assignment.values("created_at")[:1]),
            _measured=Exists(measured),
        )
        .filter(_measured=False, _assigned_at__isnull=False)
        .only("id", "target_anchor_at", "target_started_at", "target_calendar")
    )
    if issue_ids is not None:
        legacy = legacy.filter(id__in=issue_ids)
    for issue in legacy:
        if not issue.target_anchor_at and (issue.target_calendar or {}).get("paused_seconds"):
            continue  # An old aggregate pause total cannot prove the last uninterrupted interval.
        anchor = max(issue.target_anchor_at or issue.target_started_at, issue._assigned_at, start)
        stopped = (issue.target_calendar or {}).get("stopped_at")
        proven_end = min(end, datetime.fromisoformat(stopped)) if stopped else end
        if anchor < proven_end:
            periods[issue.id].append((anchor, proven_end))
    windows = available_windows(workspace, [user], start, end).get(user.id, [])
    result = {}
    for issue_id, segments in periods.items():
        merged = []
        for a, b in sorted(segments):
            if merged and a <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
            else:
                merged.append((a, b))
        result[issue_id] = sum(seconds_in(windows, a, b) for a, b in merged)
    from .ticket_completion import day_totals

    return {**result, **day_totals(workspace, user, day, issue_ids)}
