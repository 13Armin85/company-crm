"""Bale command routing and confirmation. Public handler imports remain stable."""

from rest_framework.exceptions import NotFound
from plane.db.models import BaleOutbox
from . import forms, notifications, operations as ops, report_flow
from .binding import audit, settings_change
from .config import web_url
from .conversation import Conversation, Reply, index, link_button, parts, shortcut
from .interface import home_keyboard, page_buttons, screen
from .presentation import number
from .commands.account import (
    split_command as split_command,
    account_links as account_links,
    pair_reply as pair_reply,
    choose_workspace as choose_workspace,
    MENU as MENU,
    HELP as HELP,
    PAIR as PAIR,
)
from .commands.calendar import _calendar_bounds as _calendar_bounds, calendar as calendar
from .commands.tasks import work as work
from .commands.events import (
    _time_or_day as _time_or_day,
    _event_input as _event_input,
    event_values as event_values,
    event_action as event_action,
    _event_commit as _event_commit,
)
from .commands.leave import _leave_period as _leave_period, leave_action as leave_action, _leave_commit as _leave_commit
from .commands.notices import _notification_page as _notification_page
from .commands import reports
from .commands.calendar import date_picker


TEXT_STEPS = forms.TEXT_STEPS


_REPORT_ACTIONS = {
    "/reportpage",
    "/reportadd",
    "/reportedit",
    "/reportdrop",
    "/reportsave",
    "/reporthistory",
    "/reportoptions",
    "/reportsuggest",
    "/reportprevious",
    "/reporttemplates",
    "/reportuse",
}


def confirm(ctx, chat, value, update_id):
    pending = chat.pending(value)
    kind, data = pending["operation"], pending["data"]
    buttons = []
    if kind == "report.save":
        message, record = report_flow.save(ctx, chat, data)
        buttons = [[shortcut("📝 گزارش کار", "report")]]
    elif kind in {"event.create", "event.update", "event.cancel"}:
        message, record = _event_commit(ctx, kind, data)
        buttons = [[shortcut("📅 تقویم", "calendar")], link_button("باز کردن تقویم سامانه", web_url("calendar"))]
        if kind != "event.cancel":
            token = chat.reference("event", str(record))
            buttons.insert(0, [chat.action("مشاهدهٔ رویداد", f"/eventshow {token}")])
    elif kind in {"leave.create", "leave.update", "leave.cancel", "leave.version"}:
        message, record = _leave_commit(ctx, kind, data)
        button = chat.action("مشاهدهٔ درخواست", f"/leaveshow {chat.reference('leave', str(record))}")
        buttons = [[button, shortcut("مرخصی‌های من", "leave")]]
        if kind != "leave.cancel":
            buttons.append(link_button("تکمیل و امضا در سامانه", web_url(f"leave-requests/{record}")))
    elif kind in {"notifications.read", "notifications.read_all"}:
        record = data.get("id", "")
        count = notifications.mark_read(ctx.binding, ctx, record)
        message = f"{number(count)} اعلان به‌عنوان خوانده‌شده ثبت شد."
        buttons = [[shortcut("🔔 اعلان‌ها", "notices")]]
    elif kind == "notifications.preference":
        ctx.data = {"action": "notifications", "value": data["enabled"]}
        settings_change(ctx.workspace, ctx.user, ctx)
        record = ctx.binding.pk
        message = "ارسال خودکار اعلان‌ها فعال شد." if data["enabled"] else "ارسال خودکار اعلان‌ها متوقف شد."
        buttons = [[shortcut("🔔 اعلان‌ها", "notices")]]
    else:
        raise NotFound("این عملیات قابل انجام نیست.")
    audit(ctx.workspace, ctx.user, kind, record_id=record, update_id=update_id)
    return screen(message, buttons, details=kind.startswith("event.") and ctx.details)


def dispatch(account, binding, text, update_id, *, user_input=None, prompt=None):
    cmd, value = split_command(text)
    if not binding:
        if cmd in {"/account", "/workspace"}:
            return choose_workspace(account, value if cmd == "/workspace" else "")
        return pair_reply()
    ctx = ops.Context(binding)
    chat = Conversation(ctx)
    if cmd == "/action" and user_input is None:
        cmd, value = split_command(chat.resolve("action", value))
    if user_input is None and cmd not in {"/form", "/back", "/cancel"}:
        chat.state.pop("form", None)
    if user_input is not None:
        result = forms.input_text(ctx, chat, user_input, prompt)
    elif cmd == "/form":
        result = forms.select(ctx, chat, value)
    elif cmd in {"/account", "/workspace"}:
        result = choose_workspace(account, value if cmd == "/workspace" else "", chat)
        if cmd == "/account":
            label, target = (
                ("توقف اعلان خودکار", "off") if ctx.binding.notifications else ("فعال‌سازی اعلان خودکار", "on")
            )
            result.buttons.insert(0, [chat.action(label, f"/noticepush {target}")])
    elif cmd == "/confirm":
        result = confirm(ctx, chat, value, update_id)
    elif cmd in {"/cancel", "/back"}:
        if value:
            chat.pending(value)
        if cmd == "/back":
            chat.state.pop("pending", None)
        elif value:
            chat.state.pop("form", None)
        else:
            chat.state.pop("pending", None)
            chat.state.pop("form", None)
        result = screen("مرحله لغو شد.")
    elif cmd in {"/start", "/menu", "/help"}:
        chat.state.pop("pending", None)
        result = Reply(MENU + ("\n\n" + HELP if cmd == "/help" else ""), home_keyboard(ctx))
    elif cmd == "/today":
        result = work(ctx, chat, value)
    elif cmd == "/task":
        record = chat.resolve("task", value)
        data = ops.tasks(ctx, ctx.today, "all", 1, record_id=record,
                         audience="all" if ops.can_view_team_tasks(ctx) else "mine")
        if not data["results"]:
            raise NotFound("کار دیگر در دسترس نیست.")
        result = screen(
            ops.public_task(data["results"][0], ctx.details),
            [[shortcut("📋 کارهای من", "today")], link_button("باز کردن در سامانه", web_url("my-work"))],
            details=ctx.details,
        )
    elif cmd == "/calendar":
        result = calendar(ctx, chat, value)
    elif cmd == "/taskcalendar":
        result = date_picker(ctx, chat, value, "tasks")
    elif cmd == "/reportcalendar":
        result = date_picker(ctx, chat, value, "reports")
    elif cmd == "/calref":
        result = calendar(ctx, chat, chat.resolve("calendar", value))
    elif cmd in {"/event", "/eventshow", "/eventedit", "/eventcancel", "/people"}:
        result = event_action(ctx, chat, cmd, value)
    elif cmd == "/report":
        result = report_flow.open_report(ctx, chat, value)
    elif cmd == "/teamreports":
        result = reports.team(ctx, chat, value)
    elif cmd == "/personreport":
        result = reports.person(ctx, chat, value)
    elif cmd == "/reportchanges":
        result = report_flow.staged_changes(ctx, chat)
    elif cmd == "/reportform":
        result = forms.start_report(ctx, chat)
    elif cmd in _REPORT_ACTIONS:
        result = report_flow.report_action(ctx, chat, cmd, value)
    elif cmd in {"/leave", "/leaveall", "/leavenew", "/leaveshow", "/leaveedit", "/leavecancel", "/leaveversion"}:
        result = leave_action(ctx, chat, cmd, value)
    elif cmd == "/notifications":
        result = _notification_page(ctx, chat, index(value or "1"))
    elif cmd in {"/notice", "/pushnotice"}:
        value, raw_page = parts(value, 2)
        page = index(raw_page or "1", high=10000)
        if cmd == "/pushnotice":
            if not value.isascii() or not value.isdecimal() or len(value) > 19 or not 0 < int(value) < 2**63 - 1:
                raise NotFound("اعلان در دسترس نیست.")
            notice_id = (
                BaleOutbox.objects.filter(pk=int(value), binding=binding)
                .values_list("notification_id", flat=True)
                .first()
            )
        else:
            notice_id = chat.resolve("notification", value)
        notice = notifications.rows(binding, ctx).filter(pk=notice_id).first()
        if not notice or not notifications.allowed(binding, notice, ctx):
            raise NotFound("اعلان دیگر در دسترس نیست.")
        pages = notifications.messages(notice, ctx)
        page = min(page, len(pages))
        token = chat.reference("notification", str(notice.pk))
        title = "🔔 " + pages[page - 1]
        buttons = page_buttons(chat, lambda n: f"/notice {token} | {n}", page, page < len(pages)) + [
            link_button("باز کردن در سامانه", notifications.destination(notice, details=ctx.details)),
            [shortcut("بازگشت به اعلان‌ها", "notices")],
        ]
        if notice.read_at:
            result = screen(title + "\n✓ خوانده‌شده", buttons)
        else:
            result = chat.prepare(
                "notifications.read",
                {"id": str(notice.pk)},
                title + "\n● خوانده‌نشده",
                details=False,
                label="✓ خواندم",
            )
            result.buttons.extend(row for row in buttons if row)
    elif cmd == "/readall":
        result = chat.prepare("notifications.read_all", {}, "همهٔ اعلان‌های قابل مشاهده خوانده‌شده شوند؟")
    elif cmd == "/noticepush" and value in {"on", "off"}:
        enabled = value == "on"
        text = "اعلان‌های بعدی سامانه در این گفت‌وگو ارسال شوند؟" if enabled else "ارسال خودکار اعلان‌ها متوقف شود؟"
        result = chat.prepare("notifications.preference", {"enabled": enabled}, text)
    else:
        result = screen("این گزینه در دسترس نیست.")
    chat.save()
    return result
