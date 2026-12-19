"""Batched calendar arithmetic shared by ticket clocks and daily activity totals."""

from collections import defaultdict
from plane.db.models import UserAbsence, WorkEvent
from .work_calendar import bulk_resolvers, calendar_zone


def available_windows(workspace, users, start, end):
    users = list(users)
    if not users or end <= start:
        return {}
    zone = calendar_zone(workspace)
    resolvers = bulk_resolvers(workspace, users, start.astimezone(zone).date(), end.astimezone(zone).date())
    busy = defaultdict(list)
    ids = [user.id for user in users]
    for uid, a, b in WorkEvent.objects.filter(
        workspace=workspace,
        status="planned",
        starts_at__lt=end,
        ends_at__gt=start,
        participant_rows__user_id__in=ids,
        participant_rows__deleted_at__isnull=True,
    ).values_list("participant_rows__user_id", "starts_at", "ends_at"):
        busy[uid].append((max(a, start), min(b, end)))
    from .report_absences import effective_period

    for row in UserAbsence.objects.filter(
        workspace=workspace, user_id__in=ids, status__in=["scheduled", "ended"], starts_at__lt=end, ends_at__gt=start
    ):
        period = effective_period(row)
        if period:
            busy[row.user_id].append((max(period[0], start), min(period[1], end)))
    result = {}
    for uid, resolver in resolvers.items():
        free = []
        for a, b in resolver.working_intervals(start, end):
            cursor = a
            for s, e in sorted(busy[uid]):
                if e <= cursor or s >= b:
                    continue
                if s > cursor:
                    free.append((cursor, min(s, b)))
                cursor = max(cursor, e)
                if cursor >= b:
                    break
            if cursor < b:
                free.append((cursor, b))
        result[uid] = free
    return result


def seconds_in(windows, start, end):
    return max(0, int(sum(max(0, (min(b, end) - max(a, start)).total_seconds()) for a, b in windows)))


def duration_budget(data, workspace, user, start):
    """A budget day is a full company workday; shorter days consume only their hours."""
    from .ticket_duration import duration_minutes

    duration_minutes(data)  # Shape and numeric validation remains centralized.
    zone = calendar_zone(workspace)
    first = start.astimezone(zone).date()
    if not data["days"]:
        return data["hours"] * 60 or None
    resolver = bulk_resolvers(workspace, [user], first, first)[user.id]
    from .work_calendar import _covers, _from_row

    # Use the published weekly definition, independent of holidays, leave and
    # the weekday on which the budget is entered. Deadline traversal still uses
    # actual available intervals, so Thursday contributes four hours, not a day.
    version = next(
        (row for row in resolver.company if row.effective_from >= resolver.shared_from and _covers(row, first)), None
    )
    full_day = (
        max(
            (
                sum(
                    (b - a).total_seconds() / 60
                    for a, b in _from_row(first, row, "company", version.id, version.reason).intervals(zone)
                )
                for row in version.days.all()
            ),
            default=0,
        )
        if version
        else 510
    )
    if not full_day:
        from rest_framework.exceptions import ValidationError

        raise ValidationError({"target_duration": "برنامهٔ هفتگی شرکت روز کاری ندارد."})
    return int(data["days"] * full_day + data["hours"] * 60) or None
