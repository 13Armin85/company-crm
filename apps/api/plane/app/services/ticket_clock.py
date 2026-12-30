"""Working-time clock projections; reads are batched and never write per tick."""

from collections import defaultdict
from datetime import datetime, timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from plane.db.models import Issue, IssueAssignee, TicketWorkSession, User, UserAbsence
from .work_time import available_windows, seconds_in


def clock_snapshots(issues, workspace, now=None):
    from .ticket_core import clock_running
    from .workflow_engine import company_calendar_user

    now = now or timezone.now()
    issues = [row for row in issues if row.target_started_at]
    if not issues:
        return {}
    assigned = {}
    for iid, uid in (
        IssueAssignee.objects.filter(issue_id__in=[r.id for r in issues])
        .order_by("created_at")
        .values_list("issue_id", "assignee_id")
    ):
        assigned.setdefault(iid, uid)
    owners = {}
    for row in issues:
        uid = (row.target_calendar or {}).get("user_id")
        owners[row.id] = UUID(str(uid)) if uid else assigned.get(row.id) or row.assignee_id
    users = User.objects.in_bulk({uid for uid in owners.values() if uid})
    company = company_calendar_user()
    users[company.id] = company
    periods = defaultdict(list)
    untargeted = {
        row.id
        for row in issues
        if row.target_anchor_minutes is None and (row.target_calendar or {}).get("mode") != "elapsed"
    }
    for session in TicketWorkSession.objects.filter(issue_id__in=untargeted).order_by("starts_at"):
        if session.user_id == owners[session.issue_id]:
            periods[session.issue_id].append((session.starts_at, min(session.ends_at or now, now)))
    start = min(
        [now]
        + [
            row.target_anchor_at
            for row in issues
            if row.target_anchor_at and (row.target_calendar or {}).get("mode") != "elapsed"
        ]
        + [a for pairs in periods.values() for a, b in pairs]
        + [row.target_started_at for row in issues if row.id in untargeted and row.id not in periods]
    )
    windows = available_windows(workspace, users.values(), start, now + timedelta(days=8))
    result = {}
    for issue in issues:
        if issue.recorded_work and not clock_running(issue):
            result[issue.id] = {
                "sampled_at": now.isoformat(), "seconds": issue.recorded_work["seconds"],
                "direction": 1, "windows": [], "valid_until": now.isoformat(), "running": False,
            }
            continue
        calendar = issue.target_calendar or {}
        uid = owners[issue.id] if owners[issue.id] in users else company.id
        free = windows.get(uid, [])
        running = clock_running(issue) and not calendar.get("stopped_at")
        if calendar.get("mode") == "elapsed":
            end = datetime.fromisoformat(calendar["stopped_at"]) if calendar.get("stopped_at") else now
            seconds = (
                (issue.target_at - end).total_seconds()
                if issue.target_at
                else (end - issue.target_started_at).total_seconds() - calendar.get("paused_seconds", 0)
            )
            result[issue.id] = {
                "sampled_at": now.isoformat(),
                "seconds": int(seconds),
                "direction": -1 if issue.target_at else 1,
                "windows": [[now.isoformat(), (now + timedelta(days=8)).isoformat()]] if running else [],
                "valid_until": (now + timedelta(days=7)).isoformat(),
                "running": running,
            }
            continue
        if issue.target_anchor_minutes is not None:
            if issue.target_anchor_at and calendar.get("mode") != "working" and issue.target_at:
                from .ticket_core import _remaining

                seconds = _remaining(issue, now) * 60
            elif issue.target_anchor_at:
                seconds = calendar.get("anchor_seconds", issue.target_anchor_minutes * 60) - seconds_in(
                    free, issue.target_anchor_at, now
                )
            else:
                seconds = calendar.get("remaining_seconds", issue.target_anchor_minutes * 60)
            direction = -1
        else:
            pairs = periods.get(issue.id, [])
            if not pairs:
                stopped = datetime.fromisoformat(calendar["stopped_at"]) if calendar.get("stopped_at") else now
                pairs = [(issue.target_started_at + timedelta(seconds=calendar.get("paused_seconds", 0)), stopped)]
            seconds = sum(seconds_in(free, a, b) for a, b in pairs)
            direction = 1
        future = [(max(a, now), b) for a, b in free if b > now] if running else []
        result[issue.id] = {
            "sampled_at": now.isoformat(),
            "seconds": int(seconds),
            "direction": direction,
            "windows": [[a.isoformat(), b.isoformat()] for a, b in future],
            "valid_until": (now + timedelta(days=7)).isoformat(),
            "running": running,
        }
    return result


def work_clock(issue, clock, call, now):
    """Use the call duration or project the existing ticket clock as elapsed work."""
    from .ticket_core import clock_running, effective_minutes

    if call or (issue.recorded_work and not clock_running(issue)):
        seconds = call["worked_seconds"] if call else issue.recorded_work["seconds"]
        sample = now.isoformat()
        return {
            "sampled_at": sample, "seconds": seconds, "direction": 1,
            "windows": [], "valid_until": sample, "running": False,
        }
    if not clock or clock["direction"] == 1:
        return clock
    total = (issue.target_calendar or {}).get("total")
    if total is None:
        total, _ = effective_minutes(issue)
    return {**clock, "direction": 1, "seconds": max(0, int((total or 0) * 60) - clock["seconds"])}


@transaction.atomic
def save_leave_absence(absence, actor):
    """Apply a leave change to active clocks at one instant, preserving the deadline."""
    from .entity_view_export import jalali
    from .task_visibility import current_assignee_q
    from .ticket_core import _store, clock_open_q, record
    from .work_calendar import calendar_zone

    now = timezone.now()
    workspace = absence.workspace
    running = []
    if absence.starts_at < now:
        running = list(
            Issue.objects.select_for_update(of=("self",)).filter(
                clock_open_q(), current_assignee_q([absence.user_id]),
                workspace=workspace, is_draft=False, archived_at__isnull=True,
                target_started_at__lt=absence.ends_at,
            ).select_related("state").order_by("id")
        )
    before = clock_snapshots(running, workspace, now)

    # A resumed countdown already includes work before its latest anchor.
    # Measure that history through the recorded sessions and the same calendar.
    anchored = {
        issue.id: issue.target_anchor_at for issue in running
        if issue.target_anchor_at and issue.target_anchor_minutes is not None
        and (issue.target_calendar or {}).get("mode") == "working"
        and (issue.target_calendar or {}).get("user_id") == str(absence.user_id)
        and issue.target_anchor_at > absence.starts_at
    }
    historical = defaultdict(list)
    end = min(absence.ends_at, now)
    if anchored:
        sessions = TicketWorkSession.objects.filter(
            issue_id__in=anchored, user_id=absence.user_id, starts_at__lt=end,
        ).filter(Q(ends_at__isnull=True) | Q(ends_at__gt=absence.starts_at))
        for session in sessions:
            start = max(session.starts_at, absence.starts_at)
            stop = min(session.ends_at or now, anchored[session.issue_id], end)
            if start < stop:
                historical[session.issue_id].append((start, stop))
    prior_free = []
    if historical:
        prior_free = available_windows(workspace, [absence.user], absence.starts_at, end).get(absence.user_id, [])
    absence._preserve_ticket_deadlines = True
    if absence.status == UserAbsence.Status.CANCELLED:
        absence.save(update_fields=["status", "updated_at"])
    else:
        absence.save()
    if historical:
        free = available_windows(workspace, [absence.user], absence.starts_at, end).get(absence.user_id, [])
        for issue in running:
            adjustment = sum(
                seconds_in(prior_free, start, stop) - seconds_in(free, start, stop)
                for start, stop in historical.get(issue.id, ())
            )
            if adjustment:
                calendar = dict(issue.target_calendar)
                calendar["anchor_seconds"] = calendar.get("anchor_seconds", issue.target_anchor_minutes * 60) + adjustment
                _store(issue, target_calendar=calendar)
    if not running or absence.status != UserAbsence.Status.SCHEDULED:
        return
    after = clock_snapshots(running, workspace, now)
    zone = calendar_zone(workspace)

    def timestamp(value):
        local = value.astimezone(zone)
        return f"{jalali(local.date())} {local:%H:%M}"

    start, end = timestamp(absence.starts_at), timestamp(absence.ends_at)
    for issue in running:
        first, last = before[issue.id], after[issue.id]
        correction = (first["seconds"] - last["seconds"]) * last["direction"]
        if not last["running"] or correction <= 0:
            continue
        hours = f"{correction / 3600:.4f}".rstrip("0").rstrip(".")
        record(
            issue, actor, "ticket.leave_adjusted", field="clock",
            before=first["seconds"] / 60, after=last["seconds"] / 60,
            reason=f"به علت تایید مرخصی از تاریخ {start} تا {end}، زمان تایمر به اندازهٔ {hours} ساعت کاری اصلاح شد.",
            corrected_seconds=correction, starts_at=absence.starts_at.isoformat(), ends_at=absence.ends_at.isoformat(),
        )


def refresh_deadlines(workspace, user_ids=None):
    """Re-evaluate anchored budgets after calendar/leave changes, without resetting work."""
    from .ticket_core import _deadline, _store, calendar_user, clock_open_q

    rows = Issue.objects.filter(
        clock_open_q(),
        workspace=workspace,
        is_draft=False,
        target_anchor_at__isnull=False,
        target_anchor_minutes__isnull=False,
    )
    if user_ids is not None:
        rows = rows.filter(issue_assignee__assignee_id__in=user_ids).distinct()
    for iid in rows.values_list("id", flat=True):
        with transaction.atomic():
            issue = Issue.objects.select_for_update(of=("self",)).select_related("workspace", "state").get(pk=iid)
            if (issue.target_calendar or {}).get("mode") == "elapsed":
                continue
            target = _deadline(
                issue,
                calendar_user(issue),
                issue.target_anchor_at,
                (issue.target_calendar or {}).get("anchor_seconds", issue.target_anchor_minutes * 60) / 60,
            )
            if issue.target_at != target:
                _store(issue, target_at=target, overdue_flagged_at=None, overdue_reminded_at=None)


def reassigned(issue, now):
    from .ticket_core import _deadline, _store, primary_assignee

    old = (issue.target_calendar or {}).get("user_id")
    user = primary_assignee(issue)
    if not user or not issue.target_anchor_at or str(user.id) == old:
        return
    remaining_seconds = clock_snapshots([issue], issue.workspace, now)[issue.id]["seconds"]
    remaining = remaining_seconds // 60
    calendar = {**(issue.target_calendar or {}), "user_id": str(user.id), "anchor_seconds": remaining_seconds}
    issue.target_calendar = calendar
    _store(
        issue,
        target_anchor_at=now,
        target_anchor_minutes=remaining,
        target_calendar=calendar,
        target_at=_deadline(issue, user, now, remaining_seconds / 60),
    )
