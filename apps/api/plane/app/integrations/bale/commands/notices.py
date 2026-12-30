"""Bale notices commands using the existing CRM services."""

from .. import notifications, operations as ops
from ..interface import page_buttons, screen
from ..presentation import display_date, number


def _notification_page(ctx, chat, page):
    entries, more = notifications.candidates(ctx.binding, ctx, page=page)
    buttons = []
    for notice in entries:
        token = chat.reference("notification", str(notice.pk))
        state = "✓" if notice.read_at else "●"
        date = display_date(notice.created_at.astimezone(ops.calendar_zone(ctx.workspace)).date())
        label = notifications.title(notice, details=ctx.details)
        buttons.append([chat.action(f"{state} {label} · {date}", f"/notice {token}")])
    unread = sum(
        notifications.allowed(ctx.binding, row, ctx)
        for row in notifications.rows(ctx.binding, ctx).filter(read_at__isnull=True).iterator(chunk_size=80)
    )
    header = f"🔔 اعلان‌ها\n{number(unread)} خوانده‌نشده"
    buttons += page_buttons(chat, lambda n: f"/notifications {n}", page, more)
    if unread:
        buttons.append([chat.action("✓ خواندن همه", "/readall")])
    if ctx.binding.notifications:
        header += "\nارسال خودکار فعال است."
    else:
        buttons.append([chat.action("فعال‌سازی اعلان خودکار", "/noticepush on")])
    return screen(
        header + ("\nاعلانی در این صفحه نیست." if not entries else "\n● خوانده‌نشده   ✓ خوانده‌شده"),
        buttons,
        details=ctx.details,
    )
