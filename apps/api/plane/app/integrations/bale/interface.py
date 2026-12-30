"""Native Bale keyboards for lists, navigation, and the Solar Hijri calendar."""
from datetime import timedelta

from plane.app.services.entity_view_export import jalali
from plane.app.services.work_calendar_actions import can_schedule_for

from .conversation import Reply, shortcut
from .presentation import number

MONTHS = (
    "فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
    "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند",
)
WEEKDAYS = "ش     ی     د     س     چ     پ     ج"


def page_buttons(chat, command, page, more):
    buttons = []
    if page > 1:
        buttons.append(chat.action("‹ قبلی", command(page - 1)))
    if more and page < 100:
        buttons.append(chat.action("بعدی ›", command(page + 1)))
    return [buttons] if buttons else []


def month_grid(chat, start, end, today, month_command, day_command, *, events=(), holidays=()):
    year, month, _ = map(int, jalali(start).split("/"))
    leading = (start.weekday() + 2) % 7
    count = (end - start).days + 1
    month_again = chat.action("·", month_command(start))
    cells = [month_again] * leading
    for offset in range(count):
        day = start + timedelta(days=offset)
        marker = ("◉" if day == today else "") + ("•" if day in events else "") + ("○" if day in holidays else "")
        cells.append(chat.action(number(offset + 1) + marker, day_command(day)))
    cells += [month_again] * (-len(cells) % 7)
    # Bale renders inline keyboard rows in array order. Saturday is at the right.
    rows = [list(reversed(cells[i:i + 7])) for i in range(0, len(cells), 7)]
    rows.append([
        chat.action("‹ ماه بعد", month_command(end + timedelta(days=1))),
        chat.action("ماه قبل ›", month_command(start - timedelta(days=1))),
    ])
    return f"{MONTHS[month - 1]} {number(year)}", rows


def home_keyboard(ctx):
    from .operations import can_view_team_reports, can_view_team_tasks

    return [row for row in (
        [shortcut("🔔 اعلان‌ها", "notices"), shortcut("📅 تقویم", "calendar")],
        [shortcut("📌 رویدادها", "events"), shortcut("🌿 مرخصی‌ها", "leave")],
        [shortcut("＋ ثبت رویداد", "event")] if (
            ctx.can("Dashboard.Personal.Manage") or can_schedule_for(ctx.user, ctx.user, ctx.workspace, ctx)
        ) else [],
        [item for item in (
            shortcut("📋 کارهای من", "today") if ctx.can("Issue.View") else None,
            shortcut("📝 گزارش کار", "report") if ctx.can("DailyReport.Submit") else None,
        ) if item],
        [item for item in (
            shortcut("👥 کارهای همهٔ افراد", "teamtasks") if can_view_team_tasks(ctx) else None,
            shortcut("گزارش‌های دیگران", "teamreports") if can_view_team_reports(ctx) else None,
        ) if item],
        [shortcut("⚙️ اتصال حساب", "account"), shortcut("راهنما", "help")],
    ) if row]


def screen(text, rows=(), *, details=False):
    return Reply(text, [row for row in rows if row] + [[shortcut("🏠 منوی اصلی")]], details)
