"""Read-only daily report browsing with the CRM's per-person authorization."""

from datetime import timedelta

from .. import operations as ops
from ..conversation import index, link_button, parts
from ..config import web_url
from ..interface import page_buttons, screen
from ..presentation import display_date, number, parse_date, plain


def navigation(chat, day, scope):
    command = "/teamreports" if scope == "team" else "/report"
    return [
        [
            chat.action("‹ روز بعد", f"{command} {day + timedelta(days=1)}"),
            chat.action("امروز", command),
            chat.action("روز قبل ›", f"{command} {day - timedelta(days=1)}"),
        ],
        [chat.action("📅 انتخاب تاریخ", f"/reportcalendar {scope} | {day}")],
    ]


def team(ctx, chat, value):
    raw_day, raw_page = parts(value, 2)
    day = parse_date(raw_day) if raw_day else ctx.today
    data = ops.team_reports(ctx, day, index(raw_page or "1"))
    rows = []
    for row in data["people"]:
        person = row["person"]
        key = chat.reference("person_report", {"person": person["id"], "day": day.isoformat()})
        rows.append([chat.action(f"{plain(person['name'], 40)} · {row['status_label']}", f"/personreport {key}")])
    rows += page_buttons(chat, lambda page: f"/teamreports {day} | {page}", data["page"], data["page"] < data["pages"])
    rows += navigation(chat, day, "team")
    if ctx.can("DailyReport.Submit"):
        rows.append([chat.action("گزارش من", f"/report {day}")])
    title = f"👥 گزارش‌های دیگران · {display_date(day)}"
    if not data["people"]:
        title += "\n" + (data["empty"] or "گزارشی در این صفحه نیست.")
    else:
        title += f"\n{number(data['count'])} نفر · صفحه {number(data['page'])} از {number(data['pages'])}"
    return screen(title, rows)


def person(ctx, chat, value):
    key, raw_page = parts(value, 2)
    target = chat.resolve("person_report", key)
    day = parse_date(target["day"])
    data = ops.person_report(ctx, target["person"], day)
    page = index(raw_page or "1")
    report = data["report"] or {}
    items = report.get("items", [])
    # A full activity narrative can be 2,000 characters. Keep each detailed
    # page within Bale's message limit without cutting off the report text.
    size = 1 if ctx.details else ops.PAGE_SIZE
    pages = max(1, (len(items) + size - 1) // size)
    page = min(page, pages)
    first = (page - 1) * size
    lines = [
        f"📝 {plain(data['person']['name'], 60)} · {display_date(day)}",
        report.get("status_label", data["requirement_text"]),
        f"صفحه {number(page)} از {number(pages)}",
    ]
    for position, item in enumerate(items[first : first + size], first + 1):
        text = ops.report_line(item, position, False)
        if ctx.details and item.get("text"):
            text += "\n" + plain(item["text"], 2000)
        issue = item.get("issue") or {}
        if ctx.details and not issue.get("hidden"):
            label = " · ".join(
                plain(issue.get(field), limit) for field, limit in (("number", 30), ("title", 90)) if issue.get(field)
            )
            if label:
                text += "\n   " + label
        lines.append(text)
    if not items:
        lines.append("فعالیتی برای نمایش وجود ندارد.")
    if report.get("restricted_item_count"):
        lines.append("بعضی فعالیت‌ها با سطح دسترسی فعلی قابل نمایش نیستند.")
    rows = page_buttons(chat, lambda p: f"/personreport {key} | {p}", page, page < pages)
    rows.append([chat.action("بازگشت به فهرست گزارش‌ها", f"/teamreports {day}")])
    rows.append(link_button("گزارش‌های تیم در سامانه", web_url("daily-report/team")))
    return screen("\n\n".join(lines), rows, details=ctx.details)
