"""Whole-day/hour budgets; the database keeps its existing minute storage unit."""
from rest_framework.exceptions import ValidationError


def duration_minutes(data):
    if not isinstance(data, dict) or set(data) != {"days", "hours"}:
        raise ValidationError({"target_duration": "مدت را به روز و ساعت وارد کنید."})
    days, hours = data["days"], data["hours"]
    if any(isinstance(v, bool) or not isinstance(v, int) for v in (days, hours)) or not 0 <= days <= 365 or not 0 <= hours <= 23 or days * 24 + hours > 365 * 24:
        raise ValidationError({"target_duration": "مدت حداکثر یک سال و ساعت بین صفر و ۲۳ است."})
    return (days * 24 + hours) * 60 or None


def target_duration_minutes(data, workspace, user, now=None):
    from django.utils import timezone
    from .shared_calendar import active
    now = now or timezone.now()
    if active(workspace, now):
        from .work_time import duration_budget
        return duration_budget(data, workspace, user, now)
    return duration_minutes(data)
