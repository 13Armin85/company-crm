"""Draft edits are staged in the conversation until the existing daily report API saves them."""
from rest_framework.exceptions import ValidationError

from plane.app.services import daily_report_draft, daily_reports
from . import operations as ops
from .conversation import index, parts
from .interface import page_buttons, screen
from .presentation import display_date, number, parse_clock, parse_date, plain


def _day(ctx, value):
    result = parse_date(value) if value else ctx.today
    if result > ctx.today:
        raise ValidationError("روز آینده برای گزارش کار مجاز نیست.")
    return result


def _current(ctx, chat):
    stage = chat.state.get("report")
    if not stage:
        raise ValidationError("ابتدا /report را برای روز موردنظر باز کنید.")
    day = _day(ctx, stage["day"])
    report = ops.report(ctx, day)
    current = report["report"] or {}
    if current.get("revision") != stage["revision"]:
        raise daily_reports.Conflict("گزارش هم‌زمان تغییر کرده است. /report را دوباره باز کنید.")
    rows = ops.report_items(report)
    for change in stage["edits"]:
        ordinal, item = change
        if ordinal is None:
            rows.append(item)
        elif item is None:
            rows.pop(ordinal)
        else:
            rows[ordinal] = item
    return day, report, stage, rows


def _page(rows, page, details):
    start = (page - 1) * 15
    lines = [ops.report_line(item, index + start + 1, details) for index, item in enumerate(rows[start : start + 15])]
    if len(rows) > 15:
        lines.append(f"صفحه {number(page)} از {number((len(rows) + 14) // 15)}")
    return "\n".join(lines) or "هنوز آیتمی ثبت نشده است."


def open_report(ctx, chat, value):
    ctx.require("DailyReport.Submit")
    day = _day(ctx, value)
    report = ops.report(ctx, day)
    actual = report["report"] or {}
    chat.state.pop("pending", None)
    chat.state["report"] = {"day": day.isoformat(), "revision": actual.get("revision"), "edits": []}
    return _report_screen(ctx, chat, day, report, ops.report_items(report))


def _report_screen(ctx, chat, day, payload, items, page=1, *, feedback=""):
    from .commands.reports import navigation

    actual = payload["report"] or {}
    title = f"📝 گزارش {display_date(day)} · {actual.get('status_label', payload['requirement_text'])}"
    rows = page_buttons(chat, lambda n: f"/reportpage {n}", page, page * 15 < len(items))
    if payload["can"]["edit"]:
        rows.append([chat.action("＋ افزودن فعالیت", "/reportform"), chat.action("پیشنهادها", "/reportsuggest")])
        rows.append([chat.action("گزارش قبلی", "/reportprevious"), chat.action("الگوها", "/reporttemplates")])
        if items:
            rows.append(
                [chat.action("ذخیرهٔ پیش‌نویس", "/reportsave draft"), chat.action("ثبت نهایی", "/reportsave final")]
            )
    rows.append([chat.action("سابقه", "/reporthistory"), chat.action("تغییرات آماده", "/reportchanges")])
    rows += navigation(chat, day, "mine")
    if ops.can_view_team_reports(ctx):
        rows.append([chat.action("گزارش‌های دیگران", f"/teamreports {day}")])
    return screen(
        (feedback + "\n\n" if feedback else "")
        + f"{title}\n{_page(items, page, ctx.details)}\n{payload['deadline_text']}",
        rows,
        details=ctx.details,
    )


def _from_input(chat, value, *, description=None):
    kind, text, target, effort, start, end, needs = (
        parts(value, 7, minimum=2) if description is None else (value, description, "", "", "", "", "")
    )
    if kind not in daily_reports.KIND_TITLES or len(text) > 2000:
        raise ValidationError("دستهٔ گزارش باید از فهرست باشد و شرح حداکثر ۲۰۰۰ نویسه است.")
    issue_id = project_id = None
    if target:
        field, reference = chat.resolve("report_target", target)
        if field == "ticket":
            issue_id = reference
        else:
            project_id = reference
    return {
        "kind": kind, "text": text, "issue_id": issue_id, "project_id": project_id,
        "effort_minutes": index(effort, high=1440) if effort else None,
        "start_time": parse_clock(start) if start else None, "end_time": parse_clock(end) if end else None,
        "needs_help": needs in {"yes", "بله", "help"},
        "source_kind": "issue" if issue_id else "", "source_id": issue_id or "",
    }


def _sources(ctx, day, mode):
    if mode == "suggest":
        return daily_report_draft.suggestions(ctx.workspace, ctx.user, day, ctx, include_unmeasured=True)
    if mode == "previous":
        previous = daily_reports.previous_report(ctx.workspace, ctx.user, day, ctx)
        return [
            {**item, "key": str(item["id"]), "start_time": None, "end_time": None}
            for item in (previous or {}).get("items", [])
            if item["kind"] not in {"phone", "created"} and not (item.get("issue") or {}).get("hidden")
        ]
    templates = daily_reports.templates(ctx.workspace, ctx.user)
    return [{**item, "key": str(i), "source_kind": "template", "source_id": ""} for i, item in enumerate(templates)]


def staged_changes(ctx, chat):
    ctx.require("DailyReport.Submit")
    stage = chat.state.get("report") or {}
    lines = []
    for ordinal, item in stage.get("edits", [])[:25]:
        if item is None:
            lines.append(f"حذف مورد {number(ordinal + 1)}")
        else:
            label = "افزودن" if ordinal is None else f"ویرایش مورد {number(ordinal + 1)}"
            text = f" · {plain(item['text'], 75)}" if ctx.details else ""
            lines.append(f"{label} · {daily_reports.KIND_TITLES[item['kind']]}{text}")
    return screen("\n".join(lines) or "تغییری در انتظار ذخیره نیست.",
                  [[chat.action("بازگشت به گزارش", "/reportpage")]], details=ctx.details)


def report_action(ctx, chat, cmd, value, *, description=None):
    ctx.require("DailyReport.Submit")
    day, payload, stage, items = _current(ctx, chat)
    if cmd == "/reportpage":
        return _report_screen(ctx, chat, day, payload, items, index(value or "1"))
    if cmd == "/reporthistory":
        events = daily_reports.history(ctx.workspace, ctx.user, ctx.user, day, ctx)
        return screen(
                      "\n".join(plain(row.get("title") or row.get("type"), 90) for row in events[:12])
                      or "سابقه‌ای وجود ندارد.",
                      [[chat.action("بازگشت به گزارش", "/reportpage")]])
    if cmd == "/reportoptions":
        options = daily_reports.work_options(ctx.workspace, ctx.user, value[:100], ctx, day=day)
        result = []
        for kind in ("tickets", "projects"):
            for row in options[kind][:10]:
                token = chat.reference("report_target", [kind.removesuffix("s"), row["id"]])
                name = row.get("number") or "پروژه"
                result.append(f"{token} · {name}" + (
                    f" · {plain(row.get('title') or row.get('name'), 65)}" if ctx.details else ""
                ))
        return screen("\n".join(result) or "گزینه‌ای پیدا نشد.",
                      [[chat.action("بازگشت به گزارش", "/reportpage")]], details=ctx.details)
    if cmd in {"/reportsuggest", "/reportprevious", "/reporttemplates"}:
        mode = cmd.removeprefix("/report")
        buttons = []
        for item in _sources(ctx, day, mode)[:20]:
            token = chat.reference("report_source", [mode, item["key"]])
            label = daily_reports.KIND_TITLES.get(item["kind"], item["kind"]) + (
                f" · {plain(item['text'], 64)}" if ctx.details else ""
            )
            buttons.append([chat.action(label, f"/reportuse {token}")])
        headings = {"suggest": "پیشنهادهای گزارش", "previous": "فعالیت‌های گزارش قبلی", "templates": "الگوهای فعالیت"}
        heading = headings[mode] if buttons else "مورد قابل استفاده پیدا نشد."
        buttons.append([chat.action("بازگشت به گزارش", "/reportpage")])
        return screen(heading, buttons, details=ctx.details)
    if not payload["can"]["edit"]:
        raise ValidationError(payload["lock_text"] or "گزارش در حال حاضر قابل ویرایش نیست.")
    if cmd == "/reportsave":
        if value not in {"draft", "final"} or not items:
            raise ValidationError("پس از افزودن آیتم، /reportsave draft یا /reportsave final را بفرستید.")
        label = "ثبت نهایی" if value == "final" else "ذخیرهٔ پیش‌نویس"
        return chat.prepare(
            "report.save", {"day": day.isoformat(), "revision": stage["revision"], "submit": value == "final"},
            f"{label} برای {display_date(day)} · {number(len(items))} آیتم\n{_page(items, 1, ctx.details)}",
            details=ctx.details,
        )
    if len(stage["edits"]) >= 100:
        raise ValidationError("این مرحله ۱۰۰ تغییر دارد. آن را ذخیره کنید یا دوباره باز کنید.")
    ordinal, item = None, None
    if cmd == "/reportadd":
        item = _from_input(chat, value, description=description)
    elif cmd == "/reportedit":
        raw_index, raw_item = parts(value, 2, minimum=2)
        ordinal = index(raw_index, high=len(items)) - 1
        item = _from_input(chat, raw_item)
    elif cmd == "/reportdrop":
        ordinal = index(value, high=len(items)) - 1
    elif cmd == "/reportuse":
        mode, key = chat.resolve("report_source", value)
        row = next((source for source in _sources(ctx, day, mode) if source["key"] == key), None)
        if not row:
            raise ValidationError("پیشنهاد دیگر معتبر نیست؛ فهرست را تازه کنید.")
        item = {
            "kind": row["kind"], "text": row["text"], "needs_help": row.get("needs_help", False),
            "issue_id": (row.get("issue") or {}).get("id"), "project_id": (row.get("project") or {}).get("id"),
            "source_kind": row.get("source_kind", ""), "source_id": row.get("source_id", ""),
            "start_time": row.get("start_time"), "end_time": row.get("end_time"),
        }
        if mode == "suggest" and row.get("starts_at"):
            item["start_time"] = row["starts_at"][11:16]
            item["end_time"] = row["ends_at"][11:16]
        if item["source_id"] and any(
            other["source_id"] == item["source_id"] and other["source_kind"] == item["source_kind"]
            and other["kind"] == item["kind"] for other in items
        ):
            raise ValidationError("این مورد در گزارش وجود دارد.")
    else:
        raise ValidationError("دستور گزارش معتبر نیست.")
    if ordinal is None and len(items) >= daily_reports.MAX_ITEMS:
        raise ValidationError("تعداد آیتم‌های گزارش به سقف مجاز رسیده است.")
    stage["edits"].append([ordinal, item])
    chat.state.pop("pending", None)
    return screen("تغییر آمادهٔ مرور و ذخیره است.",
                  [[chat.action("مرور گزارش", "/reportpage")],
                   [chat.action("ذخیرهٔ پیش‌نویس", "/reportsave draft"), chat.action("ثبت نهایی", "/reportsave final")]])


def add_text(ctx, chat, kind, description):
    return report_action(ctx, chat, "/reportadd", kind, description=description)


def save(ctx, chat, data):
    day, _payload, stage, items = _current(ctx, chat)
    if data["day"] != day.isoformat() or data["revision"] != stage["revision"]:
        raise ValidationError("نسخهٔ گزارش تغییر کرده است. دوباره مرور کنید.")
    daily_reports.save_day(ctx.workspace, ctx.user, day, {
        "revision": data["revision"], "items": items, "submit": data["submit"],
    }, ctx)
    result = ops.report(ctx, day)["report"]
    chat.state.pop("report", None)
    return f"گزارش {display_date(day)} · {result['status_label']} · نسخه {number(result['revision'])}", result["id"]
