"""Bale events commands using the existing CRM services."""

from rest_framework.exceptions import PermissionDenied, ValidationError
from plane.app.services import leave_requests, work_calendar_actions as events, work_event_widget
from plane.db.models import WorkEvent, WorkspaceMember
from .. import forms, operations as ops
from ..config import web_url
from ..conversation import Reply, link_button, parts, shortcut
from ..interface import screen
from ..presentation import display_date, display_moment, number, parse_clock, parse_date, plain


def _time_or_day(value):
    values = value.split()
    if len(values) not in (1, 2):
        raise ValidationError("تاریخ یا تاریخ همراه ساعت وارد کنید.")
    day = parse_date(values[0]).isoformat()
    return day, parse_clock(values[1]) if len(values) == 2 else ""


def _event_input(ctx, chat, raw):
    return event_values(ctx, chat, *parts(raw, 6, minimum=3))


def event_values(ctx, chat, kind, title, start_raw, end_raw, person_codes, description):
    personal = kind == "personal"
    if personal:
        kind = WorkEvent.Kind.EVENT
    if kind not in WorkEvent.Kind.values or len(title) > 200 or len(description) > 2000:
        raise ValidationError("نوع رویداد یا اندازهٔ متن معتبر نیست.")
    start, from_time = _time_or_day(start_raw)
    end, to_time = _time_or_day(end_raw or start_raw)
    if personal and (from_time or to_time or start != end or description):
        raise ValidationError("یادآوری شخصی یک تاریخ و عنوان دارد. برای جزئیات، رویداد کاری بسازید.")
    if personal:
        work_event_widget.require_widget_access(ctx.workspace, ctx.user, ctx)
    if bool(from_time) != bool(to_time):
        raise ValidationError("برای رویداد ساعتی هر دو ساعت شروع و پایان را وارد کنید.")
    people = [chat.resolve("person", token) for token in person_codes.split(",") if token.strip()]
    if personal and people:
        raise ValidationError("یادآوری شخصی شرکت‌کننده ندارد.")
    for person_id in people:
        person = events.member_user(ctx.workspace, person_id)
        if not events.can_schedule_for(ctx.user, person, ctx.workspace, ctx):
            raise PermissionDenied("زمان‌بندی برای شرکت‌کننده مجاز نیست.")
    if not personal and not events.can_schedule_for(ctx.user, ctx.user, ctx.workspace, ctx):
        raise PermissionDenied("مجوز ثبت رویداد ندارید.")
    data = {
        "kind": kind,
        "title": title,
        "all_day": not from_time,
        "starts_at": f"{start}T{from_time}" if from_time else start,
        "ends_at": f"{end}T{to_time}" if to_time else end,
        "description": description,
    }
    if people:
        data["participant_ids"] = people
    events._event_period(data, ops.calendar_zone(ctx.workspace))
    summary = (
        f"{plain(title, 150)}\n{display_date(start)} {number(from_time)} تا {display_date(end)} {number(to_time)}"
        + (f"\nشرکت‌کنندگان انتخاب‌شده {number(len(people))}" if people else "")
    )
    return personal, data, summary


def event_action(ctx, chat, cmd, value):
    if cmd == "/people":
        if not ctx.details:
            raise PermissionDenied("انتخاب اعضا با نام از داخل سامانه انجام می‌شود.")
        if not ctx.can("WorkSchedule.ViewOwn"):
            raise PermissionDenied("فهرست اعضا برای شما در دسترس نیست.")
        mode, query = parts(value, 2)
        substitute = mode == "leave"
        query = query if substitute else mode
        users = (
            WorkspaceMember.objects.filter(
                workspace=ctx.workspace,
                is_active=True,
                member__is_active=True,
                member__is_bot=False,
                member__display_name__icontains=query[:100],
            )
            .select_related("member")
            .order_by("member__display_name")
        )
        if substitute:
            leave_requests.require_creator(ctx.user, ctx.workspace, ctx)
            users = users.exclude(member=ctx.user)
        lines = []
        for member in users[:50]:
            if substitute or events.can_schedule_for(ctx.user, member.member, ctx.workspace, ctx):
                token = chat.reference("substitute" if substitute else "person", str(member.member_id))
                lines.append(f"{token} · {plain(member.member.display_name, 72)}")
            if len(lines) >= 15:
                break
        return Reply("\n".join(lines) or "عضوی پیدا نشد.", details=True)
    if cmd == "/event" and (not value or value.startswith("|")):
        return forms.start_event(ctx, chat, value.removeprefix("|").strip())
    if cmd == "/event":
        personal, payload, summary = _event_input(ctx, chat, value)
        return chat.prepare(
            "event.create",
            {"contents": payload, "personal": personal},
            summary if ctx.details else summary.split("\n", 1)[1],
            details=ctx.details,
        )
    if cmd == "/eventshow":
        event = ops.event_for(ctx, chat.resolve("event", value))
        data = events.serialize_event(event, ctx.user, ctx.workspace, ctx)
        names = "، ".join(plain(row["name"], 36) for row in data.get("participants", [])[:8])
        buttons = [[shortcut("📅 تقویم", "calendar")], link_button("باز کردن تقویم سامانه", web_url("calendar"))]
        if data.get("can_manage") and data["status"] != WorkEvent.Status.CANCELLED:
            buttons.insert(0, [chat.action("لغو رویداد", f"/eventcancel {value}")])
        lines = ["📌 " + ops.event_line(data, ctx.details), event.get_status_display()]
        if ctx.details:
            if names:
                lines.append("👥 شرکت‌کنندگان " + names)
            if data.get("description"):
                lines.append("📝 " + plain(data["description"], 450))
        return screen("\n".join(lines), buttons, details=ctx.details)
    reference, raw = parts(value, 2, minimum=1)
    event = ops.event_for(ctx, chat.resolve("event", reference), manage=True)
    base = {"id": str(event.pk), "version": event.updated_at.isoformat()}
    if cmd == "/eventcancel":
        return chat.prepare("event.cancel", base, "لغو رویداد " + display_moment(event.starts_at.isoformat()))
    _personal, payload, summary = _event_input(ctx, chat, raw)
    return chat.prepare(
        "event.update",
        {**base, "contents": payload},
        summary if ctx.details else "ویرایش رویداد برای ثبت آماده است.",
        details=ctx.details,
    )


def _event_commit(ctx, kind, data):
    payload = {**data.get("contents", {}), "reason": "درخواست کاربر از بله"}
    warnings = []
    if kind == "event.create":
        if data["personal"]:
            bookmark = work_event_widget.add_event(
                ctx.workspace,
                ctx.user,
                {"title": payload["title"], "date": payload["starts_at"]},
                ctx,
            )
            event = bookmark.event
        else:
            event, warnings = events.create_event(ctx.workspace, ctx.user, payload, ctx)
    else:
        # Lock before comparing the value the user reviewed with the current event.
        event = ops.event_for(ctx, data["id"], manage=True)
        locked = WorkEvent.objects.select_for_update().get(id=event.pk)
        if locked.updated_at.isoformat() != data["version"]:
            raise ValidationError("رویداد هم‌زمان تغییر کرده است. دوباره آن را باز کنید.")
        if kind == "event.update":
            event, warnings = events.update_event(ctx.workspace, ctx.user, event.pk, payload, ctx)
        else:
            event = events.cancel_event(ctx.workspace, ctx.user, event.pk, payload, ctx)
    snapshot = events.serialize_event(event, ctx.user, ctx.workspace, ctx)
    message = f"📅 رویداد · {event.get_status_display()}\n{ops.event_line(snapshot, ctx.details)}"
    for warning in warnings[:5]:
        if isinstance(warning, dict):
            summary = (
                "رویداد خارج از ساعت کاری است." if warning.get("code") == "outside_hours" else "رویداد هم‌پوشانی دارد."
            )
            message += "\n" + summary
    return message, event.pk
