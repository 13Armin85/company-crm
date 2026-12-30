"""Bale tasks commands using the existing CRM services."""

from .. import operations as ops
from ..conversation import index, parts
from ..interface import page_buttons, screen
from ..presentation import display_date, number, parse_date, plain


def work(ctx, chat, value):
    group, raw_day, raw_page = parts(value, 3)
    day = parse_date(raw_day) if raw_day else ctx.today
    payload = ops.tasks(ctx, day, group or "today", index(raw_page or "1"), specific_day=bool(raw_day))
    lines = []
    buttons = []
    for row in payload["results"]:
        key = chat.reference("task", str(row["item"]["id"]))
        position = number(len(lines) + 1)
        label = ops.public_task(row, ctx.details)
        lines.append(f"{position}. {label}")
        buttons.append([chat.action(position + ". " + plain(label, 44), f"/task {key}")])
    buttons += page_buttons(
        chat,
        lambda n: f"/today {group or 'today'} | {raw_day} | {n}",
        payload["page"],
        payload["page"] < payload["pages"],
    )
    groups = (
        ("امروز", "today"),
        ("در حال انجام", "active"),
        ("عقب‌افتاده", "overdue"),
        ("ارجاع‌های من", "sent"),
        ("انجام‌شده", "completed"),
        ("همه", "all"),
    )
    buttons += [[chat.action(label, f"/today {key}") for label, key in groups[i : i + 3]] for i in (0, 3)]
    return screen(
        f"📋 کارهای {display_date(day)} · صفحه {number(payload['page'])} از {number(payload['pages'])}\n"
        + ("\n".join(lines) or "کاری در این گروه پیدا نشد."),
        buttons,
        details=ctx.details,
    )
