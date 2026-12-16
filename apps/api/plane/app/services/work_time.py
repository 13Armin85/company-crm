"""Batched calendar arithmetic shared by ticket clocks and daily activity totals."""

from collections import defaultdict
from datetime import timedelta
from plane.db.models import UserAbsence, WorkEvent
from .work_calendar import MAX_SEARCH_DAYS, bulk_resolvers, calendar_zone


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
    """One day is that date's full working capacity (510 or 240 minutes by default)."""
    from .ticket_duration import duration_minutes

    duration_minutes(data)  # Shape and numeric validation remains centralized.
    zone = calendar_zone(workspace)
    first = start.astimezone(zone).date()
    resolver = bulk_resolvers(workspace, [user], first, first + timedelta(days=MAX_SEARCH_DAYS))[user.id]
    remaining = data["days"]
    minutes = data["hours"] * 60
    day = first
    for offset in range(MAX_SEARCH_DAYS + 1):
        intervals = resolver.day(day + timedelta(days=offset)).intervals(zone)
        if offset == 0 and not any(b > start for a, b in intervals):
            continue
        if intervals and remaining:
            minutes += sum((b - a).total_seconds() / 60 for a, b in intervals)
            remaining -= 1
        if not remaining:
            return int(minutes) or None
    from rest_framework.exceptions import ValidationError

    raise ValidationError({"target_duration": "در تقویم کاری برای این مدت روز کاری کافی وجود ندارد."})
