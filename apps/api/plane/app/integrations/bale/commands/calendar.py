"""Bale calendar commands using the existing CRM services."""

from datetime import datetime, timedelta
from rest_framework.exceptions import PermissionDenied, ValidationError
from plane.app.services.entity_view_export import jalali
from plane.db.models import WorkEvent
from .. import operations as ops
from ..conversation import index, parts
from ..interface import WEEKDAYS, month_grid, page_buttons, screen
from ..presentation import display_date, display_moment, number, parse_date, plain


def _calendar_bounds(ctx, kind, raw_day):
    day = parse_date(raw_day) if raw_day else ctx.today
    if kind == "day":
        return day, day
    if kind == "week":
        start = day - timedelta(days=(day.weekday() + 2) % 7)
        return start, start + timedelta(days=6)
    if kind == "month":
        year, month, _ = (int(part) for part in jalali(day).split("/"))
        start = parse_date(f"{year}/{month}/1")
        first_next = parse_date(f"{year}/{month + 1}/1" if month < 12 else f"{year + 1}/1/1")
        return start, first_next - timedelta(days=1)
    raise ValidationError("بازهٔ تقویم باید day، week یا month باشد.")


def date_picker(ctx, chat, value, feature):
    scope, raw_day = parts(value, 2)
    scope = scope or "mine"
    allowed = {"tasks": {"mine", "all"}, "reports": {"mine", "team"}}
    if scope not in allowed[feature]:
        raise ValidationError("دامنهٔ انتخاب تاریخ معتبر نیست.")
    if feature == "tasks":
        ctx.require("Issue.View")
        if scope == "all" and not ops.can_view_team_tasks(ctx):
            raise PermissionDenied("مجوز مشاهدهٔ کارهای دیگران را ندارید.")
        command = "/taskcalendar"
        def select_day(day):
            return f"/today all | {day} | 1 | {scope}"
        label = "کارهای همهٔ افراد" if scope == "all" else "کارهای من"
    else:
        if scope == "team" and not ops.can_view_team_reports(ctx):
            raise PermissionDenied("مجوز مشاهدهٔ گزارش‌های دیگران را ندارید.")
        if scope == "mine":
            ctx.require("DailyReport.Submit")
        command = "/reportcalendar"
        def select_day(day):
            return f"/teamreports {day}" if scope == "team" else f"/report {day}"
        label = "گزارش‌های دیگران" if scope == "team" else "گزارش من"
    start, end = _calendar_bounds(ctx, "month", raw_day)
    title, rows = month_grid(chat, start, end, ctx.today,
                             lambda day: f"{command} {scope} | {day}", select_day)
    return screen(f"📅 {label}\n{title}\n{WEEKDAYS}\nروز موردنظر را انتخاب کنید.", rows)


def calendar(ctx, chat, value):
    kind, day, page = parts(value, 3)
    start, end = _calendar_bounds(ctx, kind or "day", day)
    payload = ops.calendar(ctx, start, end)
    entries = payload["events"]
    current = day or ctx.today.isoformat()
    zone = ops.calendar_zone(ctx.workspace)
    can_schedule = payload["can_schedule"] or ctx.can("Dashboard.Personal.Manage")
    if kind == "month":
        busy = set()
        for event in entries:
            if event["status"] == WorkEvent.Status.CANCELLED:
                continue
            begins = datetime.fromisoformat(event["starts_at"]).astimezone(zone)
            ends = datetime.fromisoformat(event["ends_at"]).astimezone(zone)
            last = (ends - timedelta(microseconds=1)).date()
            first = max(begins.date(), start)
            busy.update(first + timedelta(days=i) for i in range((min(last, end) - first).days + 1))
        title, rows = month_grid(
            chat,
            start,
            end,
            ctx.today,
            lambda date: f"/calendar month | {date}",
            lambda date: f"/calendar day | {date}",
            events=busy,
            holidays={parse_date(holiday["date"]) for holiday in payload["holidays"]},
        )
        rows.extend(
            [
                [chat.action("امروز", "/calendar day"), chat.action("این هفته", "/calendar week")],
                [chat.action("＋ ثبت رویداد", f"/event | {current}")] if can_schedule else [],
            ]
        )
        return screen(
            f"📅 {title}\n{WEEKDAYS}\n◉ امروز   • رویداد   ○ تعطیل\nبرای دیدن برنامه، روز را انتخاب کنید.", rows
        )
    items = []
    for event in entries:
        if event["restricted"]:
            items.append(("بازهٔ مشغول · " + display_moment(event["starts_at"]), None))
            continue
        status = " · لغوشده" if event["status"] == WorkEvent.Status.CANCELLED else ""
        title = plain(event.get("title"), 40) if ctx.details else "رویداد"
        items.append((ops.event_line(event, ctx.details) + status, (title + status, event["id"])))
    items += [
        (f"○ {display_date(holiday['date'])} · {plain(holiday['title'], 72)}", None) for holiday in payload["holidays"]
    ]
    items += [
        (f"{display_date(row['date'])} · {row.get('label', '')}", None)
        for row in payload.get("days", [])
        if row.get("date") and not row.get("is_working")
    ]
    for row in payload.get("absences", []):
        if row.get("user_id") == str(ctx.user.id):
            moment = datetime.fromisoformat(row["starts_at"]).astimezone(zone)
            items.append(("عدم حضور من · " + display_moment(moment.isoformat()), None))
    if start == end:
        for schedule in payload.get("days", [])[:1]:
            if schedule.get("is_working"):
                items.append((number(f"برنامهٔ کاری · {schedule.get('start', '')} تا {schedule.get('end', '')}"), None))
        if payload.get("presence"):
            items.append(("اعلام حضور ثبت شده است.", None))
        if ctx.can("Issue.View"):
            due = ops.tasks(ctx, start, "today", 1)
            items += [("موعد کار · " + ops.public_task(row, ctx.details), None) for row in due["results"]]
        for interval in payload["availability"][:8]:
            items.append(
                (
                    f"{display_moment(interval['start'])} تا {display_moment(interval['end'])} · {interval['label']}",
                    None,
                )
            )
    page = index(page or "1")
    first = (page - 1) * ops.PAGE_SIZE
    visible = items[first : first + ops.PAGE_SIZE]
    heading = f"📅 {display_date(start)}" + (f" تا {display_date(end)}" if start != end else "")
    buttons = []
    for label, event in visible:
        if event:
            title, event_id = event
            key = chat.reference("event", event_id)
            buttons.append([chat.action("◷ " + title, f"/eventshow {key}")])
    buttons += page_buttons(
        chat, lambda n: f"/calendar {kind or 'day'} | {current} | {n}", page, first + ops.PAGE_SIZE < len(items)
    )
    step = timedelta(days=7 if kind == "week" else 1)
    period = "هفته" if kind == "week" else "روز"
    buttons.append(
        [
            chat.action(f"‹ {period} بعد", f"/calendar {kind or 'day'} | {start + step}"),
            chat.action("امروز", "/calendar day"),
            chat.action(f"{period} قبل ›", f"/calendar {kind or 'day'} | {start - step}"),
        ]
    )
    buttons.append(
        [
            chat.action("تقویم ماه", f"/calendar month | {current}"),
            chat.action("نمای هفته", f"/calendar week | {current}"),
        ]
    )
    if can_schedule:
        buttons.append([chat.action("＋ ثبت رویداد", f"/event | {current}")])
    if start == end:
        if ctx.can("Issue.View"):
            buttons.append([chat.action("📋 کارهای من", f"/today all | {start} | 1 | mine")])
            if ops.can_view_team_tasks(ctx):
                buttons[-1].append(chat.action("کارهای همهٔ افراد", f"/today all | {start} | 1 | all"))
        report_buttons = []
        if ctx.can("DailyReport.Submit"):
            report_buttons.append(chat.action("📝 گزارش من", f"/report {start}"))
        if ops.can_view_team_reports(ctx):
            report_buttons.append(chat.action("گزارش‌های دیگران", f"/teamreports {start}"))
        buttons.append(report_buttons)
    return screen(
        heading + "\n\n" + ("\n".join(label for label, _ in visible) or "برنامه‌ای ثبت نشده است."),
        buttons,
        details=ctx.details,
    )
