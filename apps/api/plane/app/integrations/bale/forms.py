"""Guided Bale forms that reuse CRM validation and confirmation."""
from secrets import token_urlsafe

from rest_framework.exceptions import NotFound, ValidationError

from plane.app.services import daily_reports, leave_requests, work_calendar_actions, work_event_widget
from plane.db.models import WorkEvent, WorkspaceMember

from .interface import WEEKDAYS, month_grid, screen
from .presentation import display_date, number, parse_clock, parse_date, plain

EVENT_KINDS = {"personal": "یادآوری شخصی", **dict(WorkEvent.Kind.choices)}
LEAVE_MODES = {"daily": "مرخصی روزانه", "hourly": "مرخصی ساعتی"}
TEXT_STEPS = ("title", "start_time", "end_time", "description", "person_search", "report_text")
PROMPTS = {
    "title": "عنوان رویداد را بنویسید.",
    "start_time": "ساعت شروع را وارد کنید. نمونه ۰۹:۳۰",
    "end_time": "ساعت پایان را وارد کنید. نمونه ۱۵:۰۰",
    "description": "توضیح کوتاه بنویسید یا «رد کردن» را بزنید.",
    "person_search": "بخشی از نام فرد را برای جست‌وجو بنویسید.",
    "report_text": "شرح فعالیت را بنویسید.",
}
SUGGESTED_TIMES = ("08:00", "09:00", "10:00", "12:00", "13:00", "14:00", "16:00", "17:00")


def _advance(form, step):
    form["step"] = step
    form["key"] = token_urlsafe(6)


def _start(chat, name, step, **fields):
    chat.state.pop("pending", None)
    form = {"name": name, **fields}
    chat.state["form"] = form
    _advance(form, step)
    return form


def start_event(ctx, chat, day=""):
    may_schedule = work_calendar_actions.can_schedule_for(ctx.user, ctx.user, ctx.workspace, ctx)
    may_remind = ctx.can("Dashboard.Personal.Manage")
    if not (may_schedule or may_remind):
        work_event_widget.require_widget_access(ctx.workspace, ctx.user, ctx)
    form = _start(chat, "event", "kind", anchor=(parse_date(day) if day else ctx.today).isoformat(),
                  kinds=[kind for kind in EVENT_KINDS if (may_remind if kind == "personal" else may_schedule)])
    return _render(ctx, chat, form)


def start_leave(ctx, chat, *, draft=None):
    leave_requests.require_creator(ctx.user, ctx.workspace, ctx)
    if draft:
        version = leave_requests.current_version(draft)
        if not version or version.is_locked or draft.status not in leave_requests.EDITABLE_STATUSES:
            raise ValidationError("این درخواست قابل ویرایش نیست.")
        form = _start(chat, "leave", "mode", anchor=version.start_date.isoformat(),
                      draft={"id": str(draft.pk), "revision": draft.revision})
    else:
        form = _start(chat, "leave", "mode", anchor=ctx.today.isoformat())
    return _render(ctx, chat, form)


def start_report(ctx, chat):
    ctx.require("DailyReport.Submit")
    if not chat.state.get("report"):
        raise ValidationError("ابتدا گزارش روز را باز کنید.")
    return _render(ctx, chat, _start(chat, "report", "report_kind"))


def _render(ctx, chat, form, *, error=""):
    name, step = form["name"], form["step"]

    def button(label, value):
        return chat.action(label, f"/form {form['key']} {value}")

    cancel = [button("لغو فرم", "cancel")]
    if step in {"kind", "mode", "report_kind"}:
        choices, title = {
            "kind": ({key: EVENT_KINDS[key] for key in form.get("kinds", ())}, "📅 نوع رویداد را انتخاب کنید"),
            "mode": (LEAVE_MODES, "🌿 نوع مرخصی را انتخاب کنید"),
            "report_kind": (daily_reports.KIND_TITLES, "📝 نوع فعالیت را انتخاب کنید"),
        }[step]
        return screen(title, [[button(label, key)] for key, label in choices.items()] + [cancel])
    if step in {"start_date", "end_date"}:
        from .commands.calendar import _calendar_bounds

        start, end = _calendar_bounds(ctx, "month", form["anchor"])
        def command(prefix, day):
            return f"/form {form['key']} {prefix}={day}"

        title, rows = month_grid(
            chat, start, end, ctx.today, lambda day: command("month", day), lambda day: command("date", day),
        )
        direction = "شروع" if step == "start_date" else "پایان"
        return screen(
            (error + "\n\n" if error else "") + f"📅 تاریخ {direction} را انتخاب کنید\n{title}\n{WEEKDAYS}",
            rows + [cancel],
        )
    if step == "schedule":
        return screen("◷ زمان رویداد را انتخاب کنید", [[button("تمام‌روز", "all_day"), button("ساعتی", "timed")], cancel])
    if step == "people":
        if name == "leave" and form.get("draft"):
            return screen("👥 جانشین درخواست",
                          [[button("حفظ انتخاب قبلی", "done"), button("تغییر جانشین", "search")],
                           [button("حذف جانشین", "remove")], cancel])
        return screen("👥 " + ("جانشین را انتخاب کنید" if name == "leave" else "شرکت‌کننده اضافه کنید"),
                      [[button("جست‌وجوی نام", "search"), button("ادامه", "done")], cancel])
    if step == "reason":
        return screen(
            "پس از ذخیره، با دکمهٔ «تکمیل و امضا در سامانه» دلیل و پیوست را بررسی کنید و درخواست را برای تأیید بفرستید.",
            [[button("مرور و ذخیره", "review")], cancel],
        )
    if step in TEXT_STEPS:
        rows = [[button("رد کردن", "skip")]] if step == "description" else []
        if step in {"start_time", "end_time"}:
            rows.extend([button(number(t), "time=" + t) for t in SUGGESTED_TIMES[i:i + 4]] for i in (0, 4))
            rows.append([button("انتخاب ساعت و دقیقه", "clock")])
        if step == "person_search":
            rows.append([button("ادامه", "done")])
        return screen((error + "\n\n" if error else "") + PROMPTS[step], rows + [cancel])
    if step == "hour":
        rows = [[button(number(f"{h:02}"), f"hour={h:02}") for h in range(i, i + 6)] for i in range(0, 24, 6)]
        return screen("🕒 ساعت را انتخاب کنید", rows + [cancel])
    if step == "minute":
        hour = form["hour"]
        rows = [[button(number(f"{hour}:{m:02}"), f"minute={m:02}") for m in range(i, i + 20, 5)]
                for i in (0, 20, 40)]
        return screen("🕒 دقیقه را انتخاب کنید", rows + [[button("تغییر ساعت", "clock")], cancel])
    raise NotFound("این فرم در دسترس نیست.")


def _people(ctx, chat, form, query):
    substitute = form["name"] == "leave"
    if substitute:
        leave_requests.require_creator(ctx.user, ctx.workspace, ctx)
    if not ctx.details or not ctx.can("WorkSchedule.ViewOwn"):
        raise NotFound("انتخاب اعضا در سامانه در دسترس است.")
    users = WorkspaceMember.objects.filter(
        workspace=ctx.workspace, is_active=True, member__is_active=True, member__is_bot=False,
        member__display_name__icontains=query,
    ).exclude(member=ctx.user).select_related("member").order_by("member__display_name", "id")
    rows = []
    for member in users[:60]:
        if not substitute and not work_calendar_actions.can_schedule_for(ctx.user, member.member, ctx.workspace, ctx):
            continue
        key = chat.reference("substitute" if substitute else "person", str(member.member_id))
        rows.append([chat.action(plain(member.member.display_name, 48), f"/form {form['key']} person={key}")])
        if len(rows) == 10:
            break
    rows.append([chat.action("ادامه", f"/form {form['key']} done"),
                 chat.action("لغو فرم", f"/form {form['key']} cancel")])
    return screen("نتیجهٔ جست‌وجو" if len(rows) > 1 else "عضوی پیدا نشد. برای جست‌وجوی دوباره نام دیگری بنویسید.",
                  rows, details=True)


def _period_next(ctx, form):
    if form["name"] == "leave":
        return "people" if ctx.details and ctx.can("WorkSchedule.ViewOwn") else "reason"
    return "description"


def _review(ctx, chat, form):
    from .commands.events import event_values

    name = form["name"]
    if name == "leave":
        data = {key: form[key] for key in ("mode", "start_date", "end_date", "start_time", "end_time", "substitute") if key in form}
        try:
            estimate = leave_requests.preview_duration(ctx.workspace, ctx.user, data, ctx)
        except ValidationError:
            _advance(form, "start_date")
            return _render(ctx, chat, form, error="بازه با برنامهٔ کاری سازگار نیست. تاریخ و ساعت را دوباره انتخاب کنید.")
        review = f"🌿 {LEAVE_MODES[form['mode']]}\n{display_date(form['start_date'])} تا {display_date(form['end_date'])}"
        if form["mode"] == "hourly":
            review += f"\nاز {number(form['start_time'])} تا {number(form['end_time'])}"
        review += f"\nمدت محاسبه‌شده {estimate['duration_text']}"
        if form.get("draft"):
            reply = chat.prepare("leave.update", {**form["draft"], "contents": data},
                                 review + "\nذخیرهٔ تغییرات پیش‌نویس")
        else:
            reply = chat.prepare("leave.create", data, review + "\nذخیرهٔ پیش‌نویس مرخصی")
    else:
        start, end = form["start_date"], form["end_date"]
        if form.get("timed"):
            start += " " + form["start_time"]
            end += " " + form["end_time"]
        try:
            personal, data, summary = event_values(
                ctx, chat, form["kind"], form["title"], start, end,
                ",".join(form.get("people", [])), form.get("description", ""),
            )
        except ValidationError:
            _advance(form, "start_date")
            return _render(ctx, chat, form, error="بازهٔ رویداد معتبر نیست. تاریخ و ساعت را دوباره انتخاب کنید.")
        text = summary if ctx.details else summary.split("\n", 1)[1]
        reply = chat.prepare("event.create", {"contents": data, "personal": personal},
                             f"📅 مرور {EVENT_KINDS[form['kind']]}\n{text}", details=ctx.details)
    chat.state.pop("form", None)
    return reply


def select(ctx, chat, value):
    key, _, choice = value.partition(" ")
    form = chat.state.get("form")
    if not form or form["key"] != key:
        raise NotFound("این گزینه متعلق به مرحلهٔ قبلی است.")
    name, step = form["name"], form["step"]
    if choice == "cancel":
        chat.state.pop("form")
        return screen("فرم لغو شد.")
    if step == "kind" and choice in form["kinds"]:
        form["kind"] = choice
        next_step = "title"
    elif step == "mode" and choice in LEAVE_MODES:
        form["mode"] = choice
        next_step = "start_date"
    elif step == "report_kind" and choice in daily_reports.KIND_TITLES:
        form["kind"] = choice
        next_step = "report_text"
    elif step in {"start_date", "end_date"} and choice.startswith(("month=", "date=")):
        target = parse_date(choice.split("=", 1)[1]).isoformat()
        form["anchor"] = target
        if choice.startswith("month="):
            return _render(ctx, chat, form)
        if step == "end_date" and target < form["start_date"]:
            return _render(ctx, chat, form, error="پایان باید در روز شروع یا بعد از آن باشد.")
        form[step] = target
        if step == "start_date" and form.get("kind") == "personal":
            form["end_date"] = target
            return _review(ctx, chat, form)
        if step == "start_date" and form.get("mode") == "hourly":
            form["end_date"] = target
            next_step = "start_time"
        elif step == "start_date":
            next_step = "end_date"
        elif name == "event":
            next_step = "schedule"
        else:
            next_step = "start_time" if form["mode"] == "hourly" else _period_next(ctx, form)
    elif step == "schedule" and choice in {"all_day", "timed"}:
        form["timed"] = choice == "timed"
        next_step = "start_time" if form["timed"] else "description"
    elif step in {"start_time", "end_time", "minute"} and choice == "clock":
        if step != "minute":
            form["time_field"] = step
        next_step = "hour"
    elif step == "hour" and choice.startswith("hour="):
        form["hour"] = choice.removeprefix("hour=")
        next_step = "minute"
    elif step == "minute" and choice.startswith("minute="):
        value = form.pop("hour") + ":" + choice.removeprefix("minute=")
        _advance(form, form.pop("time_field"))
        return _set_time(ctx, chat, form, value)
    elif step in {"start_time", "end_time"} and choice.startswith("time="):
        return _set_time(ctx, chat, form, choice.removeprefix("time="))
    elif step == "description" and choice == "skip":
        form.pop("description", None)
        if not ctx.details or not ctx.can("WorkSchedule.ViewOwn"):
            return _review(ctx, chat, form)
        next_step = "people"
    elif step == "people" and choice == "search":
        next_step = "person_search"
    elif step == "people" and choice == "remove" and name == "leave" and form.get("draft"):
        form["substitute"] = None
        next_step = "reason"
    elif step in {"people", "person_search"} and choice == "done":
        if name == "event":
            return _review(ctx, chat, form)
        next_step = "reason"
    elif step == "person_search" and choice.startswith("person="):
        token = choice.removeprefix("person=")
        if name == "leave":
            form["substitute"] = chat.resolve("substitute", token)
            next_step = "reason"
        else:
            chat.resolve("person", token)
            people = form.setdefault("people", [])
            if token not in people and len(people) < 10:
                people.append(token)
            next_step = "people"
    elif step == "reason" and choice == "review":
        return _review(ctx, chat, form)
    else:
        raise NotFound("این گزینه در دسترس نیست.")
    _advance(form, next_step)
    return _render(ctx, chat, form)


def _set_time(ctx, chat, form, text):
    step = form["step"]
    try:
        value = parse_clock(text)
    except ValidationError:
        return _render(ctx, chat, form, error="ساعت واردشده معتبر نیست.")
    if step == "end_time" and form["start_date"] == form["end_date"] and value <= form["start_time"]:
        return _render(ctx, chat, form, error="ساعت پایان باید پس از ساعت شروع باشد.")
    form[step] = value
    _advance(form, "end_time" if step == "start_time" else _period_next(ctx, form))
    return _render(ctx, chat, form)


def input_text(ctx, chat, text, prompt):
    form = chat.state.get("form")
    if not form or form["step"] not in TEXT_STEPS or form["key"] != prompt:
        return screen("برای ادامه از آخرین پیام فرم استفاده کنید.")
    step = form["step"]
    if len(text) > 2000:
        return _render(ctx, chat, form, error="متن حداکثر می‌تواند ۲۰۰۰ نویسه باشد.")
    if step == "person_search":
        return _people(ctx, chat, form, plain(text, 90))
    if step in {"start_time", "end_time"}:
        return _set_time(ctx, chat, form, text)
    if step == "title":
        title = plain(text, 201)
        if not title or len(title) > 200:
            return _render(ctx, chat, form, error="عنوان باید بین ۱ تا ۲۰۰ نویسه باشد.")
        form["title"] = title
        next_step = "start_date"
    elif step == "description":
        form["description"] = text
        if not ctx.details or not ctx.can("WorkSchedule.ViewOwn"):
            return _review(ctx, chat, form)
        next_step = "people"
    else:
        from . import report_flow

        if not text:
            return _render(ctx, chat, form, error="برای فعالیت یک شرح بنویسید.")
        result = report_flow.add_text(ctx, chat, form["kind"], text)
        chat.state.pop("form", None)
        return result
    _advance(form, next_step)
    return _render(ctx, chat, form)
