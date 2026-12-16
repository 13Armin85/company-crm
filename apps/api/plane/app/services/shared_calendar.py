"""One company calendar, with dated activation and published national holidays."""

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

from plane.db.models import SurfaceConfiguration, WorkHoliday


def shared_from(workspace):
    from .entity_schema import schema_request_cache
    from .work_calendar import calendar_zone

    cache = schema_request_cache.get()
    key = ("shared-calendar-policy", str(workspace.id))
    if cache is not None and key in cache:
        return cache[key]
    definition = (
        SurfaceConfiguration.objects.filter(workspace=workspace, code="work-calendar")
        .values_list("definition", flat=True)
        .first()
        or {}
    )
    value = definition.get("shared_from")
    # Existing workspaces must never acquire a retroactive shared schedule.
    result = date.fromisoformat(value) if value else workspace.created_at.astimezone(calendar_zone(workspace)).date()
    if cache is not None:
        cache[key] = result
    return result


@lru_cache(maxsize=1)
def official_holidays():
    # Versioned public facts only; never tenant/customer data or network requests.
    path = Path(__file__).parent.parent / "data" / "iran_holidays.json"
    return json.loads(path.read_text(encoding="utf-8"))


def holiday_map(workspace, start, end):
    days = {
        date.fromisoformat(key): value
        for key, value in official_holidays()["days"].items()
        if start.isoformat() <= key <= end.isoformat()
    }
    for row in WorkHoliday.objects.filter(workspace=workspace, is_active=True, date__range=(start, end)):
        days[row.date] = row.title
    return days


def active(workspace, moment):
    from .work_calendar import calendar_zone

    return moment.astimezone(calendar_zone(workspace)).date() >= shared_from(workspace)
