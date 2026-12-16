"""Permission-checked shared closures with immutable audit evidence."""

from django.db import transaction
from rest_framework.exceptions import PermissionDenied, ValidationError
from plane.db.models import WorkHoliday, Workspace
from . import work_calendar_actions as actions
from .access_control import has_permission
from .work_calendar import local_today


@transaction.atomic
def save(workspace, actor, data, request=None):
    if not has_permission(actor, workspace, "WorkCalendar.Holiday.Manage", request=request):
        raise PermissionDenied("مجوز مدیریت تعطیلات تقویم مشترک را ندارید.")
    day = actions._date(data.get("date"), "date")
    if day < local_today(workspace):
        raise ValidationError({"date": "تعطیلات گذشته قابل تغییر نیستند."})
    title = str(data.get("title") or "").strip()
    if not title or len(title) > 200:
        raise ValidationError({"title": "عنوان تعطیلی را با حداکثر ۲۰۰ نویسه وارد کنید."})
    active = data.get("is_active", True)
    if not isinstance(active, bool):
        raise ValidationError({"is_active": "وضعیت تعطیلی معتبر نیست."})
    Workspace.objects.select_for_update().get(pk=workspace.pk)
    row = WorkHoliday.objects.select_for_update().filter(workspace=workspace, date=day).first()
    before = {"title": row.title, "is_active": row.is_active} if row else None
    if row is None:
        row = WorkHoliday(workspace=workspace, date=day)
    row.title, row.is_active = title, active
    row.save(created_by_id=actor.id)
    actions._audit(
        workspace,
        actor,
        "work_holiday.changed",
        row,
        before,
        {"date": day.isoformat(), "title": title, "is_active": active},
        title,
    )
    return row
