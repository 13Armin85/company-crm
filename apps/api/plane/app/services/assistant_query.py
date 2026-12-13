"""Versioned, deterministic Persian query grammar. This module has no Django dependency."""

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from dataclasses import dataclass, replace
from datetime import date, timedelta


@dataclass(frozen=True)
class Intent:
    key: str
    title: str
    source: str
    examples: tuple[str, ...]
    filters: tuple[tuple, ...] = ()
    dated: bool = True
    default_days: int = 0


EXTRA_INTENTS = (
    Intent("tickets.ranking", "رتبه‌بندی کارها", "ticket_ranking", ("رتبه بندی افراد بر اساس تعداد تیکت های انجام شده",)),
    Intent('search.content','جست‌وجو در اطلاعات قابل مشاهده','global_search',('جستجو در اطلاعات','جستجو در همه اطلاعات'),dated=False),
    Intent('workload.activity','فعالیت ثبت‌شدهٔ افراد','people_activity',('فعالیت افراد','وضعیت فعالیت همکاران'),default_days=7),
    Intent('workload.idle','افراد بدون کار در حال انجام','people_activity',('افراد بیکار','همکاران بدون کار در حال انجام'),(('doing','eq',0),('administrator','is',False)),dated=False),
    Intent('workload.decline','کاهش فعالیت ثبت‌شده نسبت به بازهٔ قبل','people_activity',('کاهش فعالیت افراد','افت فعالیت ثبت شده','کم کاری افراد'),(('declined','is',True),),default_days=7),
    Intent(
        "portal.feedback",
        "امتیاز بازخورد درخواست‌های درگاه",
        "feedback",
        ("امتیازهای بازخورد مشتری", "بازخوردهای درگاه"),
        default_days=30,
    ),
    Intent(
        "portal.feedback_missing",
        "درخواست‌های بستهٔ واجد بازخورد بدون امتیاز",
        "feedback",
        ("بازخوردهای ثبت نشده", "درخواست های بدون بازخورد"),
        dated=False,
    ),
    Intent(
        "tickets.reopened",
        "رویدادهای بازگشایی تیکت",
        "ticket_events",
        ("تیکت های بازگشایی شده", "بازگشایی تیکت ها"),
        default_days=30,
    ),
    Intent(
        "tickets.delay_reason",
        "آخرین دلیل ثبت‌شده برای موعد فعلی",
        "ticket_delay",
        ("علت تاخیر تیکت", "دلیل دیرکرد تیکت"),
        dated=False,
    ),
    Intent(
        "org.units", "واحدهای سازمانی در دامنهٔ گزارش", "org_units", ("واحدهای سازمانی", "ساختار واحدها"), dated=False
    ),
    Intent("org.roles", "نقش‌های فعال حساب شما", "org_roles", ("نقش های سازمانی", "نقش های فعال"), dated=False),
    Intent("customers.list", "مشتریان قابل مشاهده", "directory", ("فهرست مشتریان", "مشتریان"), dated=False),
    Intent("contacts.list", "مخاطبان قابل مشاهده", "directory", ("فهرست مخاطبان", "مخاطبان"), dated=False),
    Intent("entities.query", "جست‌وجوی عنوان رکوردهای یک موجودیت", "directory", ("جستجوی موجودیت",), dated=False),
    Intent(
        "customers.open_tickets",
        "تیکت‌های باز دارای ارتباط قابل مشاهده با مشتری",
        "customer_tickets",
        ("تیکت های باز مشتریان", "کارهای باز مشتریان"),
        (("category", "ne", "done"),),
        dated=False,
    ),
    Intent(
        "customers.overdue",
        "تیکت‌های دیرکردهٔ دارای مشتری قابل مشاهده",
        "customer_tickets",
        ("تیکت های دیرکرده مشتریان", "کارهای معوق مشتریان"),
        (("late", "is", True),),
        dated=False,
    ),
    Intent(
        "tickets.deadline_detail",
        "جزئیات موعد تیکت",
        "deadlines",
        ("جزئیات موعد تیکت", "ساعت و مدت هدف تیکت"),
        dated=False,
    ),
    Intent(
        "tickets.stale", "کارهای باز بدون تغییر اخیر", "tickets", ("کارهای بدون تغییر", "تیکت های راکد"), dated=False
    ),
    Intent("tickets.by_type", "کارها به تفکیک نوع تیکت", "tickets", ("انواع تیکت", "آمار نوع تیکت"), dated=False),
    Intent(
        "tickets.aging",
        "سن کارهای باز",
        "tickets",
        ("سن کارهای باز", "عمر تیکت های باز"),
        (("category", "ne", "done"),),
        dated=False,
    ),
    Intent(
        "tickets.wait_time",
        "زمان انتظار تا شروع موعد",
        "tickets",
        ("زمان انتظار تیکت", "میانگین زمان شروع تیکت"),
        dated=False,
    ),
    Intent(
        "tickets.resolution_time",
        "زمان تقویمی رسیدگی",
        "completed",
        ("مدت رسیدگی تیکت", "میانگین زمان بسته شدن"),
        (("category", "eq", "done"),),
        default_days=30,
    ),
    Intent(
        "projects.attention",
        "کارهای فوری دیرکرده به تفکیک پروژه",
        "deadlines",
        ("پروژه های نیازمند توجه",),
        (("deadline_state", "eq", "overdue"), ("priority", "eq", "urgent"), ("kind", "eq", "project")),
        dated=False,
    ),
    Intent(
        "projects.deadlines",
        "موعدهای جاری پروژه",
        "deadlines",
        ("موعدهای پروژه", "مهلت کارهای پروژه"),
        (("deadline_state", "in", ("running", "near_due", "overdue")), ("kind", "eq", "project")),
        dated=False,
    ),
    Intent(
        "workload.by_person",
        "کارهای باز به تفکیک مسئول اصلی",
        "tickets",
        ("بار کاری افراد", "کارهای هر مسئول"),
        (("category", "ne", "done"),),
        dated=False,
    ),
    Intent(
        "org.scope_summary", "دامنهٔ گزارش شما", "scope", ("دامنه دسترسی گزارش", "چه داده هایی را می بینم"), dated=False
    ),
    Intent("routing.queue", "صف کارهای قابل مشاهده", "routing_queue", ("صف ارجاع", "صف کارها"), dated=False),
    Intent(
        "routing.sent_by_me",
        "کارهای ارجاع‌شده توسط من",
        "routing_sent",
        ("کارهای ارجاع شده توسط من", "ارجاع های ارسالی"),
        dated=False,
    ),
    Intent(
        "routing.received",
        "ارجاع‌های منتظر پذیرش من",
        "routing_responses",
        ("ارجاع های دریافتی", "ارجاع های منتظر پذیرش"),
        (("response", "eq", "pending"),),
        dated=False,
    ),
    Intent(
        "routing.responses",
        "تصمیم‌های ارجاع شخصی",
        "routing_responses",
        ("پاسخ ارجاع ها", "تصمیم های ارجاع"),
        default_days=30,
    ),
    Intent(
        "workflow.inbox", "کارتابل گردش‌کار من", "workflow", ("کارتابل گردش کار", "فرایندهای منتظر اقدام"), dated=False
    ),
    Intent(
        "workflow.pending",
        "مرحله‌های جاری گردش‌کار",
        "workflow",
        ("مرحله های جاری", "فرایندهای در جریان"),
        (("state", "eq", "running"),),
        dated=False,
    ),
    Intent(
        "workflow.overdue",
        "مرحله‌های دیرکردهٔ گردش‌کار",
        "workflow",
        ("گردش کارهای دیرکرده", "مرحله های دیرکرده"),
        (("late", "is", True),),
        dated=False,
    ),
    Intent(
        "workflow.paused",
        "مرحله‌های متوقف‌شدهٔ گردش‌کار",
        "workflow",
        ("فرایندهای متوقف", "مرحله های متوقف"),
        (("paused", "is", True),),
        dated=False,
    ),
    Intent(
        "workflow.errors",
        "خطاهای ثبت‌شدهٔ گردش‌کار",
        "workflow",
        ("خطاهای گردش کار", "فرایندهای دارای خطا"),
        (("state", "eq", "error"),),
        dated=False,
    ),
    Intent(
        "workflow.versions",
        "نسخهٔ گردش‌کارهای جاری",
        "workflow",
        ("نسخه های گردش کار", "نسخه فرایندهای فعال"),
        (("state", "eq", "running"),),
        dated=False,
    ),
    Intent(
        "daily.submission_status",
        "وضعیت ثبت گزارش روزانه",
        "daily_reports",
        ("وضعیت ثبت گزارش روزانه",),
        default_days=7,
    ),
    Intent(
        "daily.items",
        "موارد گزارش‌های روزانهٔ ثبت‌شده",
        "daily_items",
        ("جزئیات موارد گزارش روزانه", "ردیف های گزارش روزانه"),
        default_days=1,
    ),
    Intent(
        "daily.keyword",
        "جست‌وجوی لفظی گزارش‌های روزانه",
        "daily_items",
        ("جستجوی گزارش روزانه", "جستجو در گزارش روزانه"),
        default_days=7,
    ),
    Intent(
        "daily.estimated_effort",
        "تخمین ثبت‌شدهٔ تلاش",
        "daily_items",
        ("تخمین زمان تلاش", "مدت تخمینی گزارش روزانه"),
        default_days=7,
    ),
    Intent("calendar.upcoming", "برنامهٔ ثبت‌شدهٔ پیش رو", "team_schedule", ("برنامه پیش رو", "تقویم پیش رو")),
    Intent(
        "schedule.resolved",
        "منبع برنامهٔ کاری معتبر",
        "team_schedule",
        ("منبع برنامه کاری", "برنامه کاری حل شده"),
        default_days=1,
    ),
    Intent(
        "schedule.work_mode",
        "شیوهٔ ثبت‌شدهٔ برنامهٔ کاری",
        "team_schedule",
        ("شیوه برنامه کاری", "دورکاری ثبت شده"),
        default_days=1,
    ),
    Intent(
        "schedule.self_declared",
        "اعلام حضور خوداظهاری",
        "team_schedule",
        ("اعلام حضور ثبت شده", "حضور خوداظهاری"),
        default_days=1,
    ),
    Intent("leave.history", "سابقهٔ قابل مشاهدهٔ مرخصی", "leave", ("تاریخچه مرخصی", "سابقه مرخصی"), default_days=30),
    Intent("quotes.list", "نسخه‌های فعلی برآورد", "quotes", ("برآوردهای هزینه", "فهرست برآوردها"), dated=False),
    Intent(
        "quotes.pending",
        "برآوردهای ارسال‌شدهٔ منتظر تصمیم",
        "quotes",
        ("برآوردهای منتظر تصمیم", "برآوردهای منتظر پاسخ"),
        (("status", "eq", "sent"),),
        dated=False,
    ),
    Intent(
        "quotes.expiring",
        "برآوردهای منقضی یا نزدیک انقضا",
        "quotes",
        ("برآوردهای نزدیک انقضا", "برآوردهای منقضی"),
        (("expiring", "is", True), ("status", "eq", "sent")),
        dated=False,
    ),
    Intent(
        "quotes.amounts",
        "مبلغ ریالی نسخه‌های فعلی برآورد",
        "quotes",
        ("مجموع مبلغ برآورد", "مبلغ برآوردها"),
        dated=False,
    ),
    Intent("support.by_issue", "فعالیت پشتیبانی تیکت", "support", ("پشتیبانی تیکت", "رسیدگی تیکت"), default_days=30),
    Intent("support.trend", "روند ثبت فعالیت پشتیبانی", "support", ("روند پشتیبانی", "روند تماس ها"), default_days=30),
    Intent(
        "correspondence.sent",
        "مکاتبات امضاشدهٔ من",
        "correspondence",
        ("مکاتبات ارسالی", "مکاتبات امضا شده"),
        default_days=30,
    ),
    Intent(
        "correspondence.pending",
        "مکاتبات جاری قابل مشاهده",
        "correspondence",
        ("مکاتبات در انتظار", "مکاتبات در جریان"),
        (("state", "eq", "running"),),
        default_days=30,
    ),
    Intent(
        "reports.saved",
        "گزارش‌های ذخیره‌شدهٔ قابل مشاهده",
        "saved",
        ("گزارش های ذخیره شده", "گزارش های شخصی"),
        dated=False,
    ),
    Intent("dashboard.summary", "خلاصهٔ داشبورد", "briefing", ("خلاصه داشبورد", "وضعیت داشبورد"), dated=False),
    Intent(
        "notifications.pending",
        "اعلان‌های خوانده‌نشدهٔ حساب شما",
        "notifications",
        ("اعلان های خوانده نشده", "اعلان های جدید"),
        default_days=30,
    ),
    Intent(
        "help.capabilities",
        "فهرست قابلیت‌های دستیار",
        "catalog",
        ("چه چیزهایی را جواب می دهی", "قابلیت های دستیار"),
        dated=False,
    ),
    Intent(
        "help.navigation",
        "راهنمای مسیرهای مرتبط",
        "navigation",
        ("راهنمای دسترسی به بخش ها", "گزارش ها را از کجا باز کنم"),
        dated=False,
    ),
)


INTENTS = {
    item.key: item
    for item in (
        Intent(
            "tickets.count",
            "کارهای قابل مشاهده",
            "tickets",
            ("چند تیکت دارم", "تعداد کارهای من", "کل کارها"),
            dated=False,
        ),
        Intent(
            "tickets.list",
            "فهرست کارها",
            "tickets",
            ("فهرست تیکت ها", "کارها", "تیکت ها", "کارهای", "تیکت های", "تیکت", "کار"),
            dated=False,
        ),
        Intent(
            "tickets.created",
            "کارهای ثبت‌شده",
            "created",
            ("تیکت های جدید", "تیکت های ثبت شده", "کارهای جدید"),
            default_days=1,
        ),
        Intent(
            "tickets.completed",
            "کارهای بسته‌شده",
            "completed",
            ("تیکت های بسته شده", "کارهای تکمیل شده", "چند کار بسته شد"),
            (("category", "eq", "done"),),
            default_days=7,
        ),
        Intent(
            "tickets.overdue",
            "کارهای دیرکرده",
            "deadlines",
            ("تیکت های عقب افتاده", "کارای عقب افتاده", "تیکت های دیرکرده", "کارهای دیرکرده"),
            (("deadline_state", "eq", "overdue"),),
            dated=False,
        ),
        Intent(
            "tickets.near_due",
            "کارهای نزدیک موعد",
            "deadlines",
            ("تیکت های نزدیک موعد", "کارهای نزدیک موعد"),
            (("deadline_state", "eq", "near_due"),),
            dated=False,
        ),
        Intent(
            "tickets.no_target",
            "کارهای باز بدون موعد معتبر",
            "deadlines",
            ("تیکت های بدون موعد", "کارهای بدون موعد"),
            (("deadline_state", "eq", "no_target"), ("category", "ne", "done")),
            dated=False,
        ),
        Intent(
            "tickets.not_started",
            "کارهای با موعد شروع‌نشده",
            "deadlines",
            ("موعدهای شروع نشده", "تیکت های با موعد شروع نشده"),
            (("deadline_state", "eq", "not_started"),),
            dated=False,
        ),
        Intent(
            "workload.ownership_gaps",
            "کارهای باز بدون مسئول",
            "tickets",
            ("کارهای بدون مسئول", "تیکت های بدون مسئول"),
            (("has_assignee", "is", False), ("category", "ne", "done")),
            dated=False,
        ),
        Intent(
            "projects.list",
            "پروژه‌های قابل مشاهده",
            "projects",
            ("فهرست پروژه ها", "چه پروژه هایی داریم", "پروژه ها"),
            dated=False,
        ),
        Intent(
            "projects.summary",
            "خلاصهٔ کارهای قابل مشاهدهٔ پروژه",
            "projects",
            ("خلاصه پروژه", "وضعیت پروژه"),
            dated=False,
        ),
        Intent(
            "projects.completion_ratio",
            "نسبت کارهای پایان‌یافتهٔ پروژه",
            "projects",
            ("نسبت کارهای انجام شده", "درصد کارهای انجام شده"),
            dated=False,
        ),
        Intent(
            "projects.empty",
            "پروژه‌های بدون کار قابل مشاهده",
            "projects",
            ("پروژه های بدون کار",),
            (("tasks", "eq", 0),),
            dated=False,
        ),
        Intent(
            "daily.summary",
            "وضعیت گزارش‌های روزانه",
            "daily_reports",
            ("گزارش روزانه", "گزارش های روزانه", "گزارش امروز تیم"),
            default_days=1,
        ),
        Intent(
            "daily.missing",
            "گزارش‌های لازم ثبت‌نشده پس از مهلت",
            "daily_reports",
            ("گزارش های روزانه ثبت نشده", "گزارش روزانه ثبت نشده"),
            (("past_deadline", "is", True), ("status", "in", ("missing", "draft"))),
            default_days=1,
        ),
        Intent(
            "daily.blockers",
            "مانع‌های ثبت‌شده",
            "daily_reports",
            ("مانع های گزارش روزانه", "موانع گزارش روزانه"),
            (("blocker_count", "gt", 0), ("status", "in", ("submitted", "late"))),
            default_days=1,
        ),
        Intent(
            "daily.help",
            "نیاز به کمک در گزارش روزانه",
            "daily_reports",
            ("نیاز به کمک در گزارش روزانه",),
            (("help_count", "gt", 0), ("status", "in", ("submitted", "late"))),
            default_days=1,
        ),
        Intent(
            "daily.next_steps",
            "گام‌های بعدی ثبت‌شده",
            "daily_reports",
            ("گام بعدی گزارش روزانه", "گام های بعدی گزارش روزانه"),
            (("next_step_count", "gt", 0), ("status", "in", ("submitted", "late"))),
            default_days=1,
        ),
        Intent(
            "calendar.today",
            "برنامهٔ کاری و رویدادهای ثبت‌شده",
            "team_schedule",
            ("تقویم کاری", "برنامه کاری", "جلسات و ماموریت ها"),
            default_days=1,
        ),
        Intent(
            "leave.pending",
            "مرخصی‌های منتظر تصمیم",
            "leave",
            ("مرخصی های منتظر تصمیم", "مرخصی های در انتظار"),
            (("status", "eq", "pending"),),
            default_days=30,
        ),
        Intent(
            "leave.approved",
            "مرخصی‌های تأییدشده",
            "leave",
            ("مرخصی های تایید شده", "مرخصی های تأیید شده"),
            (("status", "eq", "approved"),),
            default_days=7,
        ),
        Intent(
            "leave.absences",
            "عدم حضور مستقیم ثبت‌شده",
            "leave",
            ("عدم حضور ثبت شده", "عدم حضور مستقیم"),
            (("origin", "eq", "absence"),),
            default_days=1,
        ),
        Intent(
            "extensions.pending",
            "تمدیدهای موعد تیکت منتظر تصمیم",
            "extensions",
            ("تمدیدهای منتظر تصمیم", "تمدیدهای در انتظار"),
            (("status", "eq", "pending"),),
        ),
        Intent(
            "extensions.history",
            "درخواست‌های تمدید موعد تیکت",
            "extensions",
            ("تاریخچه تمدیدها", "تمدیدهای موعد"),
            default_days=30,
        ),
        Intent("portal.requests", "درخواست‌های درگاه مشتری", "portal", ("درخواست های درگاه مشتری", "درخواست های درگاه")),
        Intent(
            "portal.triage_pending",
            "درخواست‌های در انتظار بررسی اولیه",
            "portal",
            ("درخواست های منتظر تریاژ", "درخواست های نیازمند تریاژ"),
            (("stage", "eq", "pending"), ("category", "ne", "done")),
        ),
        Intent(
            "portal.waiting_customer",
            "درخواست‌های منتظر اطلاعات مشتری",
            "portal",
            ("منتظر اطلاعات مشتری", "درخواست های منتظر مشتری"),
            (("stage", "eq", "awaiting_customer"), ("category", "ne", "done")),
        ),
        Intent(
            "support.activities",
            "فعالیت‌های پشتیبانی ثبت‌شده",
            "support",
            ("فعالیت های پشتیبانی", "فهرست پشتیبانی"),
            default_days=7,
        ),
        Intent(
            "support.calls",
            "تماس‌های تلفنی ثبت‌شده",
            "support",
            ("تماس های تلفنی", "تماس تلفنی"),
            (("kind", "eq", "phone"),),
            default_days=7,
        ),
        Intent(
            "support.duration",
            "مدت ثبت‌شدهٔ فعالیت پشتیبانی",
            "support",
            ("مدت پشتیبانی", "مجموع دقیقه های پشتیبانی"),
            default_days=7,
        ),
        Intent(
            "entities.list",
            "رکوردهای سفارشی قابل مشاهده",
            "records",
            ("رکوردهای سفارشی", "فهرست رکوردهای سفارشی"),
            dated=False,
        ),
        Intent(
            "reports.catalog",
            "گزارش‌های قابل اجرا در دستیار",
            "catalog",
            ("چه گزارش هایی دارم", "گزارش های قابل اجرا"),
            dated=False,
        ),
        Intent(
            "briefing.daily",
            "خلاصهٔ امروز",
            "briefing",
            ("امروز چه خبر", "خلاصه امروز", "چه کارهایی نیاز به توجه دارند"),
            dated=False,
        ),
    )
    + EXTRA_INTENTS
}

DIGITS = str.maketrans("يكأإٱ٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "یکااا01234567890123456789")
DATE = r"(?:[0-9]{4}-[0-9]{2}-[0-9]{2}|1[2345][0-9]{2}/[0-9]{1,2}/[0-9]{1,2})"
TICKET_SOURCES = {"tickets", "created", "completed", "deadlines"}
GROUPS = {"اولویت": "priority", "وضعیت": "category", "پروژه": "project", "نوع": "kind", "تاریخ": "day"}
PRIORITIES = {
    "فوری": "urgent",
    "اولویت بالا": "high",
    "اولویت زیاد": "high",
    "اولویت متوسط": "medium",
    "اولویت کم": "low",
    "بدون اولویت": "none",
}


@dataclass(frozen=True)
class QuerySpec:
    intent: str
    scope: str = "auto"
    period: str = ""
    priority: str = ""
    category: str = ""
    group: str = ""
    project: str = ""
    ticket: str = ""
    keyword: str = ""
    entity: str = ""
    person: str = ""
    dimension: str = ""
    measure: str = ""
    order: str = ""
    limit: int = 0


class QueryError(ValueError):
    def __init__(self, message, status="clarification_required"):
        super().__init__(message)
        self.status = status


def normalize(raw):
    value = unicodedata.normalize("NFKC", raw).translate(DIGITS).replace("\u200c", " ")
    value = "".join(c for c in value if unicodedata.category(c) not in {"Mn", "Cf"})
    return " ".join(value.strip(" ؟?!،.").split()).casefold()


def _extract(text, choices):
    for phrase, value in choices:
        pattern = rf"(?<!\S){phrase}(?!\S)"
        if match := re.search(pattern, text):
            return f"{text[: match.start()]} {text[match.end() :]}".strip(), match[0] if value is None else value
    return text, ""


def _choose(text):
    candidates = sorted(
        ((normalize(example), intent.key) for intent in INTENTS.values() if intent.source != "ticket_ranking" for example in intent.examples),
        key=lambda item: -len(item[0]),
    )
    remainder, key = _extract(text, ((re.escape(phrase), key) for phrase, key in candidates))
    if key and not _meaning_tokens(remainder):
        return "", key
    # Word order and plural spacing do not change the report being requested.
    tokens = _meaning_tokens(text)
    matches = [(len(words), intent) for phrase, intent in candidates
               if (words := _meaning_tokens(phrase)) and words == tokens]
    if matches:
        return "", max(matches, key=lambda match: match[0])[1]
    return remainder, key


FILLER = frozenset((
    "را رو لطفا لطفاً حالا فقط برای در چند چندتا تعداد فهرست چه کدام کدوم کدوما"
    " هستند است هست هستن داریم دارم بده نشان نشون نمایش بهم بگو برام میشه میتونی"
    " میخوام میخواهم می خواهیم یه یک همه از که هم و ها های هایی شده شو می کنید کن ببینم لیست"
).split())
SYNONYMS = (
    (r'(?:چه کار|چی کار) (?:می کنه|میکنه|می کند)', 'فعالیت'),
    (r"(?:سررسید|مهلت|موعد)(?:شون|شان|ش|شونم)? (?:تموم شده|تمام شده|گذشته|گذشتن)", "دیرکرده"),
    (r"عقب\s*افتاد(?:ه|ن|ند|ه اند)|به تعویق افتاده|تاخیر خورده|تأخیر خورده|معوق(?:ه)?", "دیرکرده"),
    (r"گزارش(?:ات)? روزان(?:ه|ه ها)|گزارش کار روزانه", "گزارش روزانه"),
    (r"این هفته|هفته فعلی", "هفته جاری"),
    (r"هفته پیش", "هفته قبل"),
    (r"این ماه جاری", "این ماه"),
    (r"(?:چه تعداد|چند تا|چنتا)", "تعداد"),
    (r"درحال انجام|دارن انجام میشن|دارند انجام می شوند|دارم انجام میدم", "در حال انجام"),
    (r"تسک(?: ها| های|هایی)?|وظیفه(?: ها| های)?|tickets?|tasks?", "تیکت ها"),
    (r"تیکت(?:ام| ?هام)|کار(?:ام| ?هام|های خودم)", "تیکت های من"),
    (r"تیکتای|تیکت هایی|تیکتهایی|تیکتهای|تیکتها", "تیکت های"),
    (r"کارای|کارهایی|کار هایی|کارهای|کارها", "کار های"),
    (r"پروژ(?:ه ها|ه های|ههایی|ههای)|projects?", "پروژه ها"),
    (r"overdue", "دیرکرده"),
    (r"today", "امروز"),
    (r"my", "من"),
    (r"خودمون|بچه های تیم|اعضای تیم", "تیم"),
)


def _meaning_tokens(text):
    words = []
    for word in normalize(text).split():
        if word in FILLER:
            continue
        for suffix in ("هایی", "های", "ها"):
            if word.endswith(suffix) and len(word) > len(suffix) + 1:
                word = word[:-len(suffix)]
                break
        words.append(word)
    return frozenset(words)


@lru_cache(maxsize=1)
def _vocabulary():
    words = {word for intent in INTENTS.values() for phrase in intent.examples for word in normalize(phrase).split()}
    return words | set(GROUPS) | set(PRIORITIES) | {"پروژه", "تیکت", "دیرکرده", "روزانه", "هفته", "گذشته",'سازمان','شرکت','مدیریت','مدیر','کارمند','همکار','تیم','گلوگاه','بهبود','فعالیت','عملکرد','بیکار','کمکاری','تاخیر'}


def natural_question(question):
    """Normalize common phrasing and unambiguous typos; quoted values stay literal."""
    parts = re.split(r'([«"][^»"]*[»"])', normalize(question))
    for index in range(0, len(parts), 2):
        text = parts[index]
        for pattern, replacement in SYNONYMS:
            text = re.sub(rf"(?<!\w)(?:{pattern})(?!\w)", replacement, text)
        words = []
        for word in text.split():
            if len(word) >= 4 and word not in _vocabulary() and word not in FILLER and not any(c.isdigit() for c in word):
                ranked = sorted(((SequenceMatcher(None, word, candidate).ratio(), candidate)
                                 for candidate in _vocabulary() if abs(len(candidate)-len(word)) <= 1), reverse=True)
                if ranked and ranked[0][0] >= 0.84 and (len(ranked) == 1 or ranked[0][0]-ranked[1][0] >= 0.08):
                    word = ranked[0][1]
            words.append(word)
        parts[index] = " ".join(words)
    return " ".join(" ".join(parts).split())


def suggested_intents(question, limit=5):
    text = natural_question(question)
    tokens = _meaning_tokens(re.sub(r'[«"][^»"]*[»"]', "", text))
    ranked = []
    for intent in INTENTS.values():
        score = max((len(tokens & _meaning_tokens(example)) / max(1, len(tokens | _meaning_tokens(example)))
                     for example in intent.examples), default=0)
        if score:
            ranked.append((score, intent.key))
    return [key for _, key in sorted(ranked, reverse=True)[:limit]]


def parse(question: str, previous: QuerySpec | None = None) -> QuerySpec:
    try:
        return _parse(question, previous)
    except QueryError as error:
        if "فقط برای مشاهده" in str(error):
            raise
        interpreted = natural_question(question)
        try:
            return _parse(interpreted, previous)
        except QueryError:
            expanded = semantic_question(interpreted)
            if expanded != interpreted:
                try: return _parse(expanded, previous)
                except QueryError: pass
            raise error from None


def semantic_question(text):
    """Recognize report concepts independently of sentence shape; retain unknown filters."""
    common={'پروژه':'فهرست پروژه ها','تیم':'بار کاری افراد','گزارش':'گزارش روزانه','وظایف':'فهرست تیکت ها','پشتیبانی':'فعالیت های پشتیبانی','در حال انجام':'فهرست تیکت ها در حال انجام','انجام شده':'فهرست تیکت ها بسته','باز':'فهرست تیکت ها باز','بسته':'فهرست تیکت ها بسته'}
    if text in common:return common[text]
    concepts = (
        (r'کم\s*کار(?:ی|تر)?|افت (?:فعالیت|عملکرد)|کاهش (?:فعالیت|عملکرد)|کمتر کار', 'workload.decline'),
        (r'بی\s*کار(?:ی|ها)?|بدون کار|کار ندار(?:د|ند|ن)|تسکی ندار(?:د|ند|ن)', 'workload.idle'),
        (r'بهبود|گلوگاه(?:ها)?|ایراد(?:ات)?|مشکلات|نقاط ضعف|بهره وری|پیشنهاد(?:ات)?', 'briefing.daily'),
        (r'بار\s*کاری|تقسیم کار|توزیع کار', 'workload.by_person'),
        (r'دیرکرد(?:ها)?|تاخیر(?:ها)?|تأخیر(?:ها)?|دیرکرده|معوق(?:ها)?', 'tickets.overdue'),
        (r'راکد|بلاتکلیف|بدون پیشرفت|بدون تغییر', 'tickets.stale'),
        (r'بدون مسئول|بدون گیرنده|بی صاحب', 'workload.ownership_gaps'),
        (r'فعالیت|عملکرد|کارکرد', 'workload.activity'),
    )
    # Literal project names and keywords are never classified or rewritten.
    parts = re.split(r'([«"][^»"]*[»"])',text)
    plain = ' '.join(parts[::2])
    for pattern,key in concepts:
        if not re.search(rf'(?<!\w)(?:{pattern})(?!\w)',plain):continue
        for index in range(0,len(parts),2):
            chunk=re.sub(rf'(?<!\w)(?:{pattern})(?!\w)',' ',parts[index])
            chunk=re.sub(r'(?<!\w)(?:افراد|فردی|همکاران|همکار|کارمند(?:ان)?|کارکنان|نفر|کسی|چه کسی|کی|سازمان|شرکت|تیکت(?: های| ها)?|کار(?: های| ها)?|وضعیت|بیشتر|بهتر|شده|شده اند|شدن|هستن|هستند|بررسی|کنید|چیه|چیست|نشونم|بیار|بیاور|ببینم|بدهید|بده)(?!\w)',' ',chunk)
            parts[index]=chunk
        remainder=' '.join(' '.join(parts).split())
        return INTENTS[key].examples[0]+' '+remainder
    return text


def _parse(question: str, previous: QuerySpec | None = None) -> QuerySpec:
    text = normalize(question)
    normalized_question = text
    if not text:
        raise QueryError("یک سؤال یا یکی از پرسش‌های پیشنهادی را انتخاب کنید.")
    if re.search(r"(?<!\w)(حذف|ویرایش|ارجاع بده|ارسال کن|تایید کن|تأیید کن|رد کن|sql|select|update)(?!\w)", text):
        raise QueryError("پرسش‌های دستیار فقط برای مشاهده و تحلیل داده‌های ثبت‌شده هستند.", "unsupported")
    if text == "گزارش امروز تیم":
        return QuerySpec("daily.summary", scope="team", period="امروز")
    exact = next((item for item in INTENTS.values() if item.source != "ticket_ranking" and text in map(normalize, item.examples)), None)
    if exact:
        return QuerySpec(
            exact.key, scope="self" if exact.key == "tickets.count" and text.endswith(("من", "دارم")) else "auto"
        )
    text, project = _extract_quoted(text, "پروژه", ("خلاصه", "وضعیت", "موعدهای", "مهلت کارهای"))
    text, ticket = _extract_quoted(text, "تیکت", ("موعد", "هدف", "پشتیبانی", "رسیدگی", "تاخیر", "دیرکرد"))
    text, keyword = _extract_quoted(text, "عبارت")
    text, entity = _extract_quoted(text, "موجودیت", ("جستجوی",))
    text, person = _extract_quoted(text, 'فرد')
    from .assistant_analysis import normalize_quantities, ranking, ticket_question

    text = normalize_quantities(text)
    text, scope = _extract(text, (("همه افراد", "all"), ("تیم(?: من)?", "team"), ("خودم|من", "self")))
    text, period = _extract(
        text,
        (
            (rf"از {DATE} تا {DATE}|{DATE}", None),
            (r"\d{1,3} روز (?:اخیر|گذشته)", None),
            ("هفته (?:قبل|گذشته|جاری|اخیر|بعد|آینده)|ماه (?:قبل|گذشته)|این ماه|امروز|دیروز|فردا", None),
        ),
    )
    # Keep the matched phrase for dates; no fragments of arbitrary text enter the report definition.
    text, group = _extract(text, ((f"به تفکیک {word}", value) for word, value in GROUPS.items()))
    text, priority = _extract(
        text,
        [(f"غیر {key}", f"!{value}") for key, value in PRIORITIES.items()]
        + [(f"{key}(?: ها)?", value) for key, value in PRIORITIES.items()],
    )
    text = " ".join(text.split())
    normalized_query_text = text
    rank = ranking(
        text, scope=scope, period=period, priority=priority, project=project,
        person=person, ticket=ticket, keyword=keyword, entity=entity, group=group,
    )
    if rank:
        return rank
    text, intent = _choose(text)
    text, category = _extract(
        text,
        (
            ("بسته (?:رو |را )?نشون نده|بسته را نشان نده|ناتمام|باز", "!done"),
            ("در حال انجام", "in_progress"),
            ("بسته", "done"),
        ),
    )
    remainder = re.sub(
        r"(?<!\S)(?:را|رو|لطفا|حالا|فقط|برای|در|چند|چندتا|تعداد|فهرست|چه|کدام|کدوم"
        r"|هستند|داریم|دارم|چقدر است|نشان بده|نشون بده|نمایش بده|همین ها را نشان بده)(?!\S)",
        " ",
        text,
    )
    if intent in {"tickets.count", "tickets.list"} and re.search(
        r"(?<!\S)(چند|چندتا|تعداد)(?!\S)", normalized_question
    ):
        intent = "tickets.count"
    if intent and not scope and re.search(r"(?<!\S)دارم(?!\S)", normalized_question):
        scope = "self"
    if remainder.strip():
        if not (keyword or entity):
            composed = ticket_question(
                normalized_query_text, scope=scope or "auto", period=period, priority=priority,
                project=project, person=person, ticket=ticket, group=group,
            )
            if composed:
                validate_spec(composed)
                return composed
        raise QueryError(
            "این عبارت یا فیلتر قابل تشخیص نیست. یک پرسش پیشنهادی را انتخاب کنید یا فیلترها را جداگانه اضافه کنید.",
            "unsupported",
        )
    if not intent and not previous:
        raise QueryError("موضوع پرسش را مشخص کنید؛ برای نمونه تیکت، پروژه یا گزارش روزانه.")
    spec = QuerySpec(intent) if intent else previous
    if not intent and scope and scope != spec.scope:
        raise QueryError("برای تغییر دامنه، موضوع پرسش را دوباره بنویسید.")
    spec = replace(
        spec,
        **{
            key: value
            for key, value in {
                "scope": scope,
                "period": period,
                "priority": priority,
                "category": category,
                "group": group,
                "project": project,
                "ticket": ticket,
                "keyword": keyword,
                "entity": entity,
                'person': person,
            }.items()
            if value
        },
    )
    validate_spec(spec)
    return spec


def _extract_quoted(text, noun, keep_after=()):
    match = re.search(rf'(?<!\S){noun}\s+[«"]([^»"]{{1,100}})[»"]', text)
    if not match:
        return text, ""
    prefix = text[: match.start()].strip()
    mention = f" {noun} " if keep_after and prefix.endswith(keep_after) else " "
    return f"{prefix}{mention}{text[match.end() :]}".strip(), match[1].strip()


def validate_spec(spec):
    if spec.intent == "tickets.ranking":
        from .assistant_analysis import validate_rank

        validate_rank(spec)
        return
    if spec.person and INTENTS[spec.intent].source not in TICKET_SOURCES | {'briefing','people_activity','daily_reports','daily_items','team_schedule','leave'}:
        raise QueryError('این گزارش فیلتر فرد را نمی‌پذیرد.')
    intent = INTENTS[spec.intent]
    if spec.period and not intent.dated:
        raise QueryError("این شاخص وضعیت فعلی را نشان می‌دهد. برای بازه، کارهای ثبت‌شده یا بسته‌شده را بپرسید.")
    if (
        any((spec.priority, spec.category))
        and intent.source not in TICKET_SOURCES
        or spec.group
        and intent.source not in TICKET_SOURCES | {"support"}
        or spec.project
        and intent.source not in (TICKET_SOURCES | {"projects",'briefing'})
    ):
        raise QueryError("این فیلتر یا گروه‌بندی برای منبع انتخاب‌شده در دسترس نیست.")
    if spec.group == "day" and intent.source not in {"created", "completed", "support"}:
        raise QueryError("گروه‌بندی تاریخی برای کارهای ثبت‌شده و بسته‌شده در دسترس است.")
    if intent.source == "support" and spec.group and spec.group not in {"kind", "day"}:
        raise QueryError("فعالیت پشتیبانی بر اساس نوع یا روز گروه‌بندی می‌شود.")
    if spec.ticket and intent.source not in TICKET_SOURCES | {"support", "ticket_delay"}:
        raise QueryError("این گزارش فیلتر تیکت را نمی‌پذیرد.")
    if spec.keyword and intent.source not in {"daily_items", "directory",'global_search'}:
        raise QueryError("جست‌وجوی لفظی برای گزارش روزانه و عنوان موجودیت در دسترس است.")
    if spec.entity and spec.intent != "entities.query":
        raise QueryError("شناسهٔ موجودیت برای جست‌وجوی عنوان قابل استفاده است.")
    if spec.category and any(
        field == "category"
        and (op, value) != ("ne" if spec.category.startswith("!") else "eq", spec.category.lstrip("!"))
        for field, op, value in intent.filters
    ):
        raise QueryError("فیلتر وضعیت با موضوع پرسش سازگار نیست.")


def solar_date(value, jalali):
    year, month, day = map(int, value.split("/"))
    target = f"{year:04}/{month:02}/{day:02}"
    low, high = date(year + 620, 1, 1).toordinal(), date(year + 623, 1, 1).toordinal()
    while low < high:
        mid = (low + high) // 2
        if jalali(date.fromordinal(mid)) < target:
            low = mid + 1
        else:
            high = mid
    result = date.fromordinal(low)
    if jalali(result) != target:
        raise ValueError("invalid Solar Hijri date")
    return result


def date_range(spec, today, jalali):
    period = spec.period
    if not period:
        if spec.intent == "calendar.upcoming":
            return today + timedelta(days=1), today + timedelta(days=7)
        days = INTENTS[spec.intent].default_days
        return (today - timedelta(days=days - 1), today) if days else None
    if period in {"امروز", "دیروز", "فردا"}:
        selected = today + timedelta(days={"امروز": 0, "دیروز": -1, "فردا": 1}[period])
        return selected, selected
    if period == "هفته اخیر" or "روز " in period:
        days = 7 if period == "هفته اخیر" else int(period.split()[0])
        if days < 1:
            raise QueryError("تعداد روزهای بازه باید بیشتر از صفر باشد.")
        return today - timedelta(days=days - 1), today
    if period.startswith("هفته "):
        week = today - timedelta(days=(today.weekday() - 5) % 7)
        offset = -7 if period.endswith(("قبل", "گذشته")) else 7 if period.endswith(("بعد", "آینده")) else 0
        start = week + timedelta(days=offset)
        return start, start + timedelta(days=6)
    try:
        if "ماه" in period:
            year, month, _ = map(int, jalali(today).split("/"))
            if period != "این ماه":
                month -= 1
                if month == 0:
                    year, month = year - 1, 12
            start = solar_date(f"{year}/{month}/1", jalali)
            end = today if period == "این ماه" else solar_date(jalali(today)[:7] + "/1", jalali) - timedelta(days=1)
            return start, end
        values = period.removeprefix("از ").split(" تا ")
        dates = [solar_date(value, jalali) if "/" in value else date.fromisoformat(value) for value in values]
        if dates[0] > dates[-1] or dates[-1] == date.max:
            raise ValueError("reversed")
        return dates[0], dates[-1]
    except ValueError as exc:
        raise QueryError("تاریخ یا ترتیب بازه معتبر نیست.") from exc
