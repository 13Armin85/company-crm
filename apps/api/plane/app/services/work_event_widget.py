"""Server-owned personal event lists and non-destructive calendar day copies."""

from datetime import date, timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import Prefetch
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from plane.db.models import WorkEvent, WorkEventBookmark, WorkEventParticipant
from . import work_calendar_actions as actions
from .access_control import has_permission
from .work_calendar import calendar_zone


def require_widget_access(workspace, actor, request=None):
    actions.member_user(workspace, actor.id)
    if not has_permission(actor, workspace, "Dashboard.Personal.Manage", request=request):
        raise PermissionDenied()


def visible_event(workspace, actor, event_id, request=None, *, lock=False):
    rows = WorkEvent.objects.select_for_update() if lock else WorkEvent.objects.all()
    try:
        event_id = UUID(str(event_id))
        event = rows.get(workspace=workspace, pk=event_id)
    except (WorkEvent.DoesNotExist, ValueError, TypeError):
        raise NotFound("رویداد پیدا نشد.")
    if not actions.can_view_event_details(actor, event, workspace, request):
        raise PermissionDenied("اجازهٔ مشاهدهٔ این رویداد را ندارید.")
    return event


def widget_item(row, actor, workspace, request=None):
    return {
        "id": str(row.id),
        "event": actions.serialize_event(row.event, actor, workspace, request),
        "completed": row.completed,
        "completed_at": row.completed_at.isoformat() if row.completed_at else None,
    }


def list_events(workspace, actor, page, request=None):
    require_widget_access(workspace, actor, request)
    size = 20
    rows = list(
        WorkEventBookmark.objects.filter(
            workspace=workspace, user=actor, event__workspace=workspace,
            event__deleted_at__isnull=True, event__status=WorkEvent.Status.PLANNED,
            event_id__in=actions.visible_events(WorkEvent.objects.all(), actor, workspace).values("id"),
        ).select_related("event__created_by", "event__updated_by").prefetch_related(
            Prefetch("event__participant_rows", queryset=WorkEventParticipant.objects.select_related("user", "created_by"))
        ).order_by("completed", "event__starts_at", "id")[(page - 1) * size:page * size + 1]
    )
    results = []
    for row in rows[:size]:
        participants = list(row.event.participant_rows.all())
        row.event._participant_ids = {item.user_id for item in participants}
        row.event._participant_names = {item.user_id: item.user.display_name for item in participants}
        if actions.can_view_event_details(actor, row.event, workspace, request):
            results.append(widget_item(row, actor, workspace, request))
    return {
        "results": results, "page": page, "has_more": len(rows) > size,
        "can_create": actions.can_schedule_for(actor, actor, workspace, request),
        "time_zone": str(calendar_zone(workspace)),
    }


def ensure_widget(workspace, actor, request=None):
    from .dashboard_layout import add_widget, personal_layout

    layout, _ = personal_layout(workspace, actor)
    if any(widget.get("type") == "events" for tab in layout.tabs for widget in tab.get("widgets", [])):
        return
    target = next((tab for tab in layout.tabs if any(w.get("type") == "calendar" for w in tab.get("widgets", []))), None)
    add_widget(workspace, actor, "events", target["id"] if target else None, layout.tabs, layout.revision, request=request)


def _bookmark(workspace, actor, event, request=None):
    row, created = WorkEventBookmark.all_objects.select_for_update().get_or_create(
        workspace=workspace, user=actor, event=event,
    )
    if created or row.deleted_at is not None:
        row.deleted_at, row.completed, row.completed_at = None, False, None
        row.save(created_by_id=actor.id)
        actions._audit(workspace, actor, "event_widget.added", row, None, {"event_id": str(event.id)}, "ثبت در ویجت رویدادها")
    ensure_widget(workspace, actor, request)
    return row


@transaction.atomic
def add_event(workspace, actor, data, request=None):
    require_widget_access(workspace, actor, request)
    if not isinstance(data, dict):
        raise ValidationError("اطلاعات رویداد معتبر نیست.")
    if data.get("event_id"):
        if "title" in data or "date" in data:
            raise ValidationError("شناسهٔ رویداد را جدا از عنوان و تاریخ ارسال کنید.")
        event = visible_event(workspace, actor, data["event_id"], request)
    else:
        if not isinstance(data.get("title"), str):
            raise ValidationError({"title": "عنوان رویداد الزامی است."})
        day = actions._date(data.get("date"), "date")
        if day == date.max:
            raise ValidationError({"date": "تاریخ رویداد خارج از بازهٔ مجاز است."})
        day = day.isoformat()
        event, _ = actions.create_event(workspace, actor, {
            "kind": "event", "title": data["title"], "all_day": True,
            "starts_at": day, "ends_at": day, "participant_ids": [str(actor.id)],
        }, request, personal=True)
    if event.status != WorkEvent.Status.PLANNED:
        raise ValidationError("رویداد لغوشده را نمی‌توان به ویجت افزود.")
    return _bookmark(workspace, actor, event, request)


@transaction.atomic
def change_event(workspace, actor, event_id, data, request=None, *, remove=False):
    require_widget_access(workspace, actor, request)
    if not isinstance(data, dict):
        raise ValidationError("اطلاعات رویداد معتبر نیست.")
    try:
        row = WorkEventBookmark.objects.select_for_update().select_related("event").get(
            workspace=workspace, user=actor, event_id=event_id, event__workspace=workspace,
            event__deleted_at__isnull=True, event__status=WorkEvent.Status.PLANNED,
        )
    except WorkEventBookmark.DoesNotExist:
        raise NotFound("رویداد در ویجت شما پیدا نشد.")
    if not actions.can_view_event_details(actor, row.event, workspace, request):
        raise PermissionDenied()
    before = {"completed": row.completed, "event_id": str(event_id)}
    if remove:
        row.deleted_at = timezone.now()
    else:
        if type(data.get("completed")) is not bool:
            raise ValidationError({"completed": "وضعیت انجام‌شدن معتبر نیست."})
        if row.completed == data["completed"]:
            return row
        row.completed = data["completed"]
        row.completed_at = timezone.now() if row.completed else None
    row.save(created_by_id=actor.id)
    actions._audit(
        workspace, actor, "event_widget.removed" if remove else "event_widget.completed", row, before,
        {"completed": row.completed, "completed_at": row.completed_at, "event_id": str(event_id)},
        "حذف از ویجت" if remove else "تغییر وضعیت توسط خود فرد",
    )
    return row


@transaction.atomic
def copy_event(workspace, actor, event_id, data, request=None):
    actions.member_user(workspace, actor.id)
    if not isinstance(data, dict):
        raise ValidationError("اطلاعات رویداد معتبر نیست.")
    if not actions.can_schedule_for(actor, actor, workspace, request):
        raise PermissionDenied()
    source = visible_event(workspace, actor, event_id, request, lock=True)
    remove = data.get("remove_original", False)
    if type(remove) is not bool:
        raise ValidationError({"remove_original": "انتخاب حذف از روز اصلی معتبر نیست."})
    manages = actions.can_manage_event(actor, source, workspace, request)
    if remove and not manages:
        raise PermissionDenied("اجازهٔ حذف رویداد از روز اصلی را ندارید.")
    target = actions._date(data.get("date"), "date")
    zone = calendar_zone(workspace)
    start, end = source.starts_at.astimezone(zone), source.ends_at.astimezone(zone)
    if target == start.date():
        raise ValidationError({"date": "روز مقصد باید با روز اصلی متفاوت باشد."})
    delta = target - start.date()
    try:
        start, end = start + delta, end + delta
    except (ValueError, OverflowError):
        raise ValidationError({"date": "روز مقصد خارج از بازهٔ مجاز است."})
    existing = WorkEvent.objects.filter(
        workspace=workspace, copied_from=source, created_by=actor, starts_at=start, status=WorkEvent.Status.PLANNED,
    ).first()
    if not existing:
        if source.status != WorkEvent.Status.PLANNED:
            raise ValidationError("رویداد لغوشده قابل انتقال نیست.")
        event, _ = actions.create_event(workspace, actor, {
            "kind": source.kind, "title": source.title, "description": source.description,
            "private_note": actions.serialize_event(source, actor, workspace, request).get("private_note", ""), "all_day": source.all_day,
            "visibility": source.visibility if manages else "personal",
            "starts_at": start.date().isoformat() if source.all_day else start.isoformat(),
            "ends_at": (end - timedelta(microseconds=1)).date().isoformat() if source.all_day else end.isoformat(),
            "participant_ids": [str(uid) for uid in actions.event_participant_ids(source)] if manages else [str(actor.id)],
        }, request, personal=not actions.event_participant_ids(source))
        event.copied_from = source
        event.save(update_fields=["copied_from"], disable_auto_set_user=True)
    else:
        event = existing
    if has_permission(actor, workspace, "Dashboard.Personal.Manage", request=request) and WorkEventBookmark.objects.filter(workspace=workspace, user=actor, event=source).exists():
        _bookmark(workspace, actor, event, request)
    if remove and source.status == WorkEvent.Status.PLANNED:
        actions.cancel_event(workspace, actor, source.id, {"reason": "انتقال به روز دیگر با انتخاب حذف از روز اصلی"}, request)
    return event
