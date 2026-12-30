"""Bale leave commands using the existing CRM services."""

from rest_framework.exceptions import ValidationError
from plane.app.services import leave_requests
from .. import forms, operations as ops
from ..config import web_url
from ..conversation import index, link_button, parts, shortcut
from ..interface import page_buttons, screen
from ..presentation import display_date, number, plain
from .events import _time_or_day


def _leave_period(ctx, raw, chat):
    mode, start_raw, end_raw, substitute = parts(raw, 4, minimum=3)
    start, from_time = _time_or_day(start_raw)
    end, to_time = _time_or_day(end_raw)
    data = {"mode": mode, "start_date": start, "end_date": end}
    if mode == "hourly":
        data.update(start_time=from_time, end_time=to_time)
    elif from_time or to_time:
        raise ValidationError("برای مرخصی روزانه فقط تاریخ وارد کنید.")
    if substitute:
        data["substitute"] = chat.resolve("substitute", substitute)
    estimate = leave_requests.preview_duration(ctx.workspace, ctx.user, data, ctx)
    return data, f"{display_date(start)} تا {display_date(end)} · {estimate['duration_text']}"


def leave_action(ctx, chat, cmd, value):
    if cmd in {"/leave", "/leaveall"}:
        all_requests = cmd == "/leaveall"
        if all_requests:
            ctx.require("LeaveRequest.ViewAll")
            status, page = parts(value, 2)
        else:
            status, page = "", value
        page = index(page or "1")
        offset = (page - 1) * ops.PAGE_SIZE
        rows = (
            leave_requests.visible_queryset(ctx.user, ctx.workspace, ctx)
            .select_related("requester")
            .order_by("-created_at", "-id")
        )
        if not all_requests:
            rows = rows.filter(requester=ctx.user)
        if status and status not in leave_requests.STATUS_TITLES:
            raise ValidationError("وضعیت درخواست معتبر نیست.")
        if status:
            rows = rows.filter(status=status)
        rows = list(rows[offset : offset + ops.PAGE_SIZE + 1])
        buttons = []
        for row in rows[: ops.PAGE_SIZE]:
            token = chat.reference("leave", str(row.pk))
            label = f"{number(row.number)} · {leave_requests.STATUS_TITLES[row.status]}"
            if all_requests and ctx.details:
                label += " · " + plain(row.requester.display_name, 32)
            buttons.append([chat.action(label, f"/leaveshow {token}")])
        buttons += page_buttons(
            chat,
            lambda n: f"/leaveall {status} | {n}" if all_requests else f"/leave {n}",
            page,
            len(rows) > ops.PAGE_SIZE,
        )
        if all_requests:
            filters = list(leave_requests.STATUS_TITLES.items())
            buttons.extend(
                [chat.action(label, f"/leaveall {key}") for key, label in filters[i : i + 3]]
                for i in range(0, len(filters), 3)
            )
            buttons.append([chat.action("همهٔ وضعیت‌ها", "/leaveall"), shortcut("مرخصی‌های من", "leave")])
        elif ctx.can("LeaveRequest.ViewAll"):
            buttons.append([chat.action("درخواست‌های کارکنان", "/leaveall")])
        if ctx.can("LeaveRequest.Create"):
            buttons.append([chat.action("＋ ثبت مرخصی", "/leavenew")])
        header = "🌿 درخواست‌های کارکنان" if all_requests else "🌿 مرخصی‌های من"
        if status:
            header += " · " + leave_requests.STATUS_TITLES[status]
        return screen(
            header + ("\nدرخواستی در این صفحه نیست." if not rows else "\nدرخواست را برای دیدن جزئیات انتخاب کنید."),
            buttons,
            details=all_requests and ctx.details,
        )
    if cmd == "/leavenew":
        if not value:
            return forms.start_leave(ctx, chat)
        data, text = _leave_period(ctx, value, chat)
        return chat.prepare("leave.create", data, "ذخیرهٔ پیش‌نویس مرخصی\n" + text)
    token, raw = parts(value, 2, minimum=1)
    row = ops.leave_for(ctx, chat.resolve("leave", token), allow_admin=cmd == "/leaveshow")
    if cmd == "/leaveshow":
        data = leave_requests.request_payload(row, ctx.user, ctx)
        actions = data["actions"]
        current = data.get("current") or {}
        history = leave_requests.history(row)
        labels = [plain(item.get("title") or item.get("type"), 58) for item in history[:6]]
        buttons = [
            [chat.action(label, f"/{command} {token}")]
            for key, label, command in (
                ("can_edit", "ویرایش پیش‌نویس", "leaveedit"),
                ("can_new_version", "ساخت نسخهٔ تازه", "leaveversion"),
                ("can_cancel", "لغو درخواست", "leavecancel"),
            )
            if actions[key]
        ]
        buttons.append(
            link_button(
                "پیش‌نمایش و امضا در سامانه" if data["is_mine"] else "باز کردن درخواست در سامانه",
                web_url(f"leave-requests/{row.pk}"),
            )
        )
        buttons.append(
            [shortcut("مرخصی‌های من", "leave")] if data["is_mine"] else [chat.action("درخواست‌های کارکنان", "/leaveall")]
        )
        name = f"\nدرخواست‌دهنده {plain(row.requester.display_name, 50)}" if not data["is_mine"] and ctx.details else ""
        period = (
            f"\n{leave_requests.period_text(leave_requests.current_version(row), ctx.workspace)}" if current else ""
        )
        return screen(
            f"🌿 {number(row.number)} · {data['status_label']}{name}{period}\n{current.get('duration_text', '')}"
            + ("\n\nسابقه\n" + "\n".join(labels) if any(labels) else ""),
            buttons,
            details=bool(name),
        )
    base = {"id": str(row.pk), "revision": row.revision}
    if cmd == "/leavecancel":
        return chat.prepare("leave.cancel", base, f"لغو درخواست {row.number}")
    if cmd == "/leaveversion":
        return chat.prepare("leave.version", base, f"ساخت نسخهٔ تازه برای درخواست {row.number}")
    if not raw:
        return forms.start_leave(ctx, chat, draft=row)
    data, text = _leave_period(ctx, raw, chat)
    return chat.prepare("leave.update", {**base, "contents": data}, f"ویرایش پیش‌نویس {row.number}\n{text}")


def _leave_commit(ctx, kind, data):
    if kind == "leave.create":
        row = leave_requests.create(ctx.workspace, ctx.user, data, ctx)
    else:
        row = ops.leave_for(ctx, data["id"])
        if kind == "leave.update":
            current = leave_requests.current_version(row)
            # Medical notes and attachments never enter chat or its conversation store.
            payload = {
                **data["contents"],
                "reason": current.reason,
                "attachments": current.attachment_ids,
                "revision": data["revision"],
            }
            if "substitute" not in payload:
                payload["substitute"] = str(current.substitute_id) if current.substitute_id else None
            row = leave_requests.update(ctx.workspace, ctx.user, row.pk, payload, ctx)
        elif kind == "leave.version":
            row = leave_requests.new_version(ctx.workspace, ctx.user, row.pk, {"revision": data["revision"]}, ctx)
        else:
            row = leave_requests.cancel(
                ctx.workspace,
                ctx.user,
                row.pk,
                {
                    "revision": data["revision"],
                    "reason": "لغو به درخواست کاربر از بله",
                },
                ctx,
            )
    message = f"🌿 درخواست {number(row.number)} · {leave_requests.STATUS_TITLES[row.status]}"
    if row.status in leave_requests.EDITABLE_STATUSES:
        message += "\nبرای ارسال به گردش تأیید، پیش‌نمایش را در سامانه بررسی و امضا کنید."
    return message, row.pk
