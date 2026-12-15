"""Read-only, workspace-scoped execution and response composition."""

import logging
import re
from dataclasses import asdict, replace
from uuid import uuid4

from django.conf import settings
from django.core import signing
from django.db import OperationalError
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from . import report_sources as reports
from .access_control import has_permission
from . import assistant_policy, assistant_ranking
from .assistant_analysis import validate_rank
from .assistant_adapters import adapter, redact_contact_labels, source_allowed
from .assistant_query import INTENTS, QueryError, QuerySpec, date_range, parse, suggested_intents
from .entity_view_export import jalali
from .work_calendar import calendar_zone, local_today

logger = logging.getLogger(__name__)
CONTEXT_SALT = "crm-assistant-query-v1"
PAGE_SIZE = 15
LINK = re.compile(
    r"/(?:edit/ticket|projects|leave-requests|absences|entities/[a-z][a-z0-9_-]*)/[0-9a-f-]{36}"
    r"|/daily-report\?date=\d{4}-\d{2}-\d{2}&user=[0-9a-f-]{36}|/calendar|/support-activities"
    r"|/reports/saved/[0-9a-f-]{36}|/inbox|/organization"
)
BRIEFING = (
    (QuerySpec('workload.idle'),'افراد بدون کار در حال انجام','نفر','medium'),
    (QuerySpec('workload.decline'),'کاهش فعالیت ثبت‌شده','نفر','medium'),
    (QuerySpec('workload.ownership_gaps'),'کارهای باز بدون مسئول','کار','high'),
    (QuerySpec('tickets.stale'),'کارهای بدون پیشرفت اخیر','کار','medium'),
    (QuerySpec("tickets.overdue", priority="urgent"), "کارهای فوری دیرکرده", "تیکت", "high"),
    (QuerySpec("extensions.pending"), "تمدیدهای موعد در انتظار", "درخواست", "medium"),
    (QuerySpec("daily.help"), "نیاز به کمک در گزارش امروز", "مورد", "medium"),
    (QuerySpec("workflow.overdue"), "مرحله‌های دیرکردهٔ گردش‌کار", "مرحله", "high"),
    (QuerySpec("routing.queue"), "کارهای در صف ارجاع", "کار", "medium"),
    (QuerySpec("quotes.expiring"), "برآوردهای منتظر تصمیم نزدیک انقضا", "برآورد", "medium"),
)
PERSONAL_BRIEFING = (
    (QuerySpec('tickets.overdue'), 'کارهای عقب‌افتادهٔ من', 'کار', 'high'),
    (QuerySpec('tickets.near_due'), 'مهلت‌های نزدیک من', 'کار', 'high'),
    (QuerySpec('workflow.inbox'), 'اقدام‌های منتظر من', 'اقدام', 'high'),
    (QuerySpec('extensions.pending'), 'تمدیدهای مرتبط با من در انتظار تصمیم', 'درخواست', 'medium'),
    (QuerySpec('daily.missing'), 'گزارش روزانهٔ ثبت‌نشدهٔ من', 'گزارش', 'medium'),
    (QuerySpec('tickets.not_started'), 'کارهای شروع‌نشدهٔ من', 'کار', 'medium'),
    (QuerySpec('notifications.pending'), 'اعلان‌های نخواندهٔ من', 'اعلان', 'medium'),
)
PERSONAL_ACTIONS = {
    'tickets.overdue': 'مانع کار را مشخص کنید و در صورت نیاز از صفحهٔ تیکت درخواست تمدید بفرستید.',
    'tickets.near_due': 'کارهای نزدیک موعد را مرور کنید و رسیدگی به آن‌ها را در اولویت بگذارید.',
    'workflow.inbox': 'پرونده را باز کنید و اقدام یا تصمیمی را که منتظر شماست انجام دهید.',
    'extensions.pending': 'وضعیت درخواست تمدید یا تصمیم منتظر خودتان را پیگیری کنید.',
    'daily.missing': 'گزارش روزانهٔ خود را تکمیل و ثبت نهایی کنید.',
    'tickets.not_started': 'برای شروع کارهای واگذارشده برنامه‌ریزی کنید.',
    'notifications.pending': 'صندوق ورودی را باز کنید و اعلان‌های نخواندهٔ خود را بررسی کنید.',
}
METRIC_FIELDS = {
    "daily.help": "help_count",
    "daily.blockers": "blocker_count",
    "daily.next_steps": "next_step_count",
    "support.duration": "minutes",
    "quotes.amounts": "amount",
    "daily.estimated_effort": "estimated_minutes",
}
AVERAGES = {
    "tickets.wait_time": "wait_minutes",
    "tickets.resolution_time": "resolution_minutes",
    "portal.feedback": "rating",
}
DEFAULT_GROUPS = {
    "workload.by_person": "assignee",
    "tickets.by_type": "issue_type",
    "projects.attention": "project",
    "support.trend": "day",
}
PERSONAL_SOURCES = {"routing_sent", "routing_responses", "correspondence", "notifications", "saved", "org_roles"}
NON_TABLE_SOURCES = {"briefing", "catalog", "navigation", "scope"}
SUGGESTED_ACTIONS = {
    'workload.idle':'کارهای قابل واگذاری و برنامهٔ حضور این افراد را بررسی کنید.',
    'workload.decline':'تغییر تعداد کارهای پایان‌یافته را همراه با حجم و سختی کارها، حضور و موانع بررسی کنید.',
    'workload.ownership_gaps':'برای کارهای باز، گیرندهٔ مشخص تعیین کنید.',
    'tickets.stale':'مانع کار و گام بعدی را با مسئول آن مشخص کنید.',
    "tickets.overdue": "موعد و مسئول کارهای فوری را در صفحهٔ تیکت بررسی کنید.",
    "extensions.pending": "درخواست‌های تمدید را از صفحهٔ تیکت بررسی کنید.",
    "daily.help": "موارد نیاز به کمک را در گزارش روزانه بررسی کنید.",
    "workflow.overdue": "مهلت و مرحلهٔ جاری را در پرونده بررسی کنید.",
    "routing.queue": "کارهای منتظر را از صفحهٔ صف ارجاع بررسی کنید.",
    "quotes.expiring": "اعتبار برآورد را از صفحهٔ تیکت بررسی کنید.",
}
METHODS = {
    "tickets.overdue": "وضعیت فعلی موعد از ticket_core.deadline_states با تقویم کاری و توقف موعد.",
    "tickets.near_due": "آستانهٔ نزدیک موعد طبق سیاست تقویم کاری تیکت.",
    "tickets.completed": "زمان بسته‌شدن ثبت‌شده برای کارهایی که اکنون در دستهٔ پایان‌یافته‌اند.",
    "projects.list": "شمار کارها پس از محدودسازی دامنه و مشاهدهٔ تیکت.",
    "daily.missing": "روز مشمول گزارش پس از مهلت همان روز، شامل پیش‌نویس ثبت‌نشده.",
    "support.duration": "جمع دقیقه‌های ثبت‌شده؛ هم‌پوشانی احتمالی بین فعالیت افراد حذف نمی‌شود.",
    "quotes.amounts": "جمع ریالی آخرین نسخهٔ هر تیکت قابل مشاهده.",
    "tickets.stale": "هفت روز تقویمی بدون تغییر در فیلد آخرین به‌روزرسانی تیکت باز.",
    "tickets.wait_time": "میانگین فاصلهٔ ثبت تیکت تا زمان شروع ثبت‌شدهٔ موعد؛ فقط ردیف‌های دارای زمان شروع.",
    "tickets.resolution_time": "میانگین فاصلهٔ ثبت تا بسته‌شدن ثبت‌شده، میان تیکت‌های بستهٔ این بازه.",
    "tickets.delay_reason": "آخرین گزارش ثبت‌شده برای همین موعد. علت از گفتهٔ ثبت‌کننده گرفته می‌شود.",
}


def enabled(request, workspace):
    viewer = request.user
    return (
        settings.CRM_ASSISTANT_ENABLED
        and has_permission(viewer, workspace, "Assistant.View", request=request)
        and not viewer.is_bot
    )


def require_enabled(request, workspace):
    if not enabled(request, workspace):
        raise PermissionDenied("جست و جوی هوشمند در محدودهٔ دسترسی شما در دسترس نیست.")
    assistant_policy.bind(request, workspace)


def context_token(workspace, viewer, spec):
    return signing.dumps({"w": str(workspace.id), "u": str(viewer.id), "spec": asdict(spec)}, salt=CONTEXT_SALT)


def read_context(token, workspace, viewer):
    try:
        value = signing.loads(token, salt=CONTEXT_SALT, max_age=900)
    except signing.BadSignature as exc:
        raise QueryError("زمینهٔ پرسش منقضی شده است. موضوع را دوباره بنویسید.") from exc
    if (value["w"], value["u"]) != (str(workspace.id), str(viewer.id)):
        raise QueryError("زمینهٔ پرسش در دسترس نیست.")
    return QuerySpec(**value["spec"])


def capabilities(workspace, request):
    require_enabled(request, workspace)
    items = [INTENTS[key] for key in assistant_policy.PERSONAL_TITLES] if assistant_policy.personal(request.user, workspace, request) else INTENTS.values()
    return [
        assistant_policy.capability(item, workspace, request)
        for item in items
        if source_allowed(item, request.user, workspace, request)
    ]


def _failure(error):
    if isinstance(error, QueryError):
        return error.status, str(error)
    if isinstance(error, PermissionDenied):
        return "forbidden", "این تحلیل در محدودهٔ دسترسی شما در دسترس نیست."
    if isinstance(error, reports.TooLarge):
        return "too_large", "نتیجه از سقف اجرای هم‌زمان بیشتر است. بازه یا پروژه را محدود کنید."
    if isinstance(error, ValidationError):
        return "clarification_required", "پارامتر یا بازه با سیاست گزارش‌های این شرکت سازگار نیست."
    return "unavailable", "محاسبه در این لحظه ممکن نیست. دوباره تلاش کنید."


def _definition(intent, spec, columns, sort, period):
    filters = [
        {"field": field, "op": op, "value": list(value) if isinstance(value, tuple) else value}
        for field, op, value in intent.filters
    ]
    for field in (() if intent.source == "ticket_ranking" else ("priority", "category")):
        if value := getattr(spec, field):
            filters.append({"field": field, "op": "ne" if value.startswith("!") else "eq", "value": value.lstrip("!")})
    aggregates = [{"fn": "count"}]
    if spec.person:
        filters.append({'field':'assignee' if intent.source in {'tickets','created','completed','deadlines'} else 'person','op':'in','value':[spec.person]})
    if metric := METRIC_FIELDS.get(spec.intent):
        aggregates.append({"fn": "sum", "field": metric})
    if average := AVERAGES.get(spec.intent):
        aggregates.append({"fn": "avg", "field": average})
    if spec.intent in {"tickets.wait_time", "tickets.resolution_time"}:
        filters.append({"field": AVERAGES[spec.intent], "op": "not_empty", "value": None})
    if spec.intent == "schedule.self_declared":
        filters.append({"field": "presence_type", "op": "eq", "value": "self_reported"})
    if spec.intent == "quotes.amounts":
        filters.append({"field": "amount", "op": "not_empty", "value": None})
    group = spec.group or DEFAULT_GROUPS.get(spec.intent)
    return {
        "columns": columns,
        "filters": filters,
        "range": ({"type": "absolute", "from": period[0].isoformat(), "to": period[1].isoformat()} if period else None),
        "sort": sort,
        "group_by": [group] if group else [],
        "aggregates": aggregates,
    }


def report_plan(workspace, request, spec, now):
    if assistant_policy.bound_mode(request.user, workspace, request) is None:
        require_enabled(request, workspace)
    spec = assistant_policy.authorize(spec, workspace, request)
    viewer = request.user
    intent = INTENTS[spec.intent]
    if not source_allowed(intent, viewer, workspace, request):
        raise PermissionDenied()
    report_scope_mode(spec)
    if spec.intent in {"support.by_issue", "tickets.deadline_detail", "tickets.delay_reason"} and not spec.ticket:
        raise QueryError("شماره یا شناسهٔ تیکت را میان گیومه وارد کنید.")
    if spec.intent == "daily.keyword" and not spec.keyword:
        raise QueryError("پس از واژهٔ «عبارت»، متن جست‌وجو را میان گیومه وارد کنید.")
    if spec.intent == "entities.query" and not spec.entity:
        raise QueryError("کد موجودیت را میان گیومه وارد کنید، مانند موجودیت «customer».")
    if spec.intent=='search.content' and not spec.keyword:raise QueryError('عبارت جست‌وجو را بنویسید.')
    today = local_today(workspace, now)
    period = date_range(spec, today, jalali)
    if spec.period == "هفته جاری" and intent.source not in {"team_schedule", "leave"}:
        period = (period[0], today)
    if period and period[1] > today and intent.source not in {"team_schedule", "leave"}:
        raise QueryError("بازهٔ این شاخص نمی‌تواند شامل روزهای آینده باشد.")
    source, columns, sort = adapter(intent, spec, workspace, viewer, request)
    if spec.person:
        from .report_scope import people_scope
        from plane.db.models import User
        from .assistant_query import normalize
        scope=people_scope(viewer,workspace,request=request,team=spec.scope!='self')
        matches=[row for row in User.objects.filter(pk__in=scope.user_ids) if spec.person in {str(row.pk),normalize(row.display_name),normalize(row.username)}]
        if len(matches)!=1:raise QueryError('فرد در محدودهٔ گزارش شما یافت نشد.','no_data')
        spec=replace(spec,person=str(matches[0].pk))
    return redact_contact_labels(source, columns), _definition(intent, spec, columns, sort, period)


def _run(workspace, request, spec, now, page=1, page_size=PAGE_SIZE):
    source, definition = report_plan(workspace, request, spec, now)
    result = reports.run_source(
        workspace,
        request.user,
        source,
        definition,
        page=page,
        page_size=page_size,
        request=request,
        now=now,
        scope_mode=report_scope_mode(spec),
    )
    for offset, row in enumerate(result["rows"]):
        row["key"] = f"{page}-{offset}"
        if row["link"] and not LINK.fullmatch(row["link"]):
            row["link"] = None
    return result


def report_scope_mode(spec):
    if INTENTS[spec.intent].source in PERSONAL_SOURCES:
        if spec.scope not in {"auto", "self"}:
            raise QueryError("این گزارش برای حساب خودتان اجرا می‌شود.")
        return "self"
    return spec.scope


def briefing(workspace, request, now=None, query=None):
    require_enabled(request, workspace)
    now = now or timezone.now()
    metrics = []
    personal = assistant_policy.personal(request.user, workspace, request)
    for spec, label, unit, severity in (PERSONAL_BRIEFING if personal else BRIEFING):
        if query:
            if query.project and INTENTS[spec.intent].source not in {'tickets','created','completed','deadlines','projects'}:continue
            if query.person and INTENTS[spec.intent].source not in {'tickets','created','completed','deadlines','people_activity','daily_reports'}:continue
            spec=replace(spec,scope=query.scope,project=query.project,person=query.person)
        if not source_allowed(INTENTS[spec.intent], request.user, workspace, request):
            continue
        try:
            result = _run(workspace, request, spec, now, page_size=3)
        except (QueryError, PermissionDenied, ValidationError, reports.TooLarge, OperationalError) as error:
            status, message = _failure(error)
            metrics.append({"key": spec.intent, "label": label, "status": status, "reason": message, "value": None})
            continue
        count = result["aggregates"][-1]["value"]
        metrics.append(
            {
                "key": spec.intent,
                "label": label,
                "unit": unit,
                "status": "ok",
                "value": count,
                "severity": severity,
                "method": METHODS.get(spec.intent, result["aggregates"][-1]["method"]),
                "action": (PERSONAL_ACTIONS if personal else SUGGESTED_ACTIONS)[spec.intent] if count else None,
                "question": assistant_policy.capability(INTENTS[spec.intent], workspace, request)['examples'][0] + (" فوری" if spec.priority else ""),
                "evidence": [row for row in result["rows"] if row["link"]],
            }
        )
    return {"as_of": now.astimezone(calendar_zone(workspace)).isoformat(), "mode": 'personal' if personal else 'organization', "metrics": metrics}


def answer(workspace, request, *, question="", token="", page=1):
    require_enabled(request, workspace)
    viewer = request.user
    now = timezone.now()
    request_id = str(uuid4())
    base = {
        "answer_id": request_id,
        "request_id": request_id,
        "as_of": now.astimezone(calendar_zone(workspace)).isoformat(),
    }
    if "؛" in question:
        questions = [part.strip() for part in question.split("؛") if part.strip()]
        if not 1 <= len(questions) <= 3:
            return {**base, "status": "clarification_required", "answer_fa": "حداکثر سه پرسش مستقل را با «؛» جدا کنید."}
        return {
            **base,
            "status": "ok",
            "answer_fa": "پاسخ پرسش‌ها",
            "parts": [{"question": part, "answer": answer(workspace, request, question=part)} for part in questions],
        }
    spec = None
    try:
        if question:
            try:
                from .assistant_language import interpret
                spec = interpret(workspace, request, question)
            except QueryError as error:
                if not token or error.status != "clarification_required":
                    raise
                spec = interpret(workspace, request, question, read_context(token, workspace, viewer))
        else:
            spec = read_context(token, workspace, viewer) if token else None
        if spec is None:
            raise QueryError("یک سؤال وارد کنید.")
        spec = assistant_policy.authorize(spec, workspace, request)
        intent = INTENTS[spec.intent]
        title = assistant_policy.capability(intent, workspace, request)['title']
        if intent.source == "ticket_ranking":
            validate_rank(spec)
            title = assistant_ranking.title(spec)
        if intent.source == "briefing":
            return {
                **base,
                "status": "ok",
                "intent": spec.intent,
                "answer_fa": title,
                "metrics": briefing(workspace, request, now, spec)["metrics"],
            }
        if intent.source == "catalog":
            return {
                **base,
                "status": "ok",
                "intent": spec.intent,
                "answer_fa": title,
                "capabilities": capabilities(workspace, request),
            }
        if intent.source == "scope":
            from .report_scope import people_scope

            effective = people_scope(viewer, workspace, request=request, team=spec.scope != "self")
            return {
                **base,
                "status": "ok",
                "intent": spec.intent,
                "answer_fa": title,
                "scope": {"team": effective.team, "all": effective.all_people, "people": len(effective.user_ids)},
                "limitations": ["هر منبع علاوه بر این دامنه، مجوز مشاهدهٔ رکوردهای خود را بررسی می‌کند."],
            }
        if intent.source == "navigation":
            from .navigation import navigation_payload

            allowed = {
                "/my-work",
                "/issues",
                "/projects",
                "/daily-report",
                "/reports",
                "/leave-requests",
                "/workflow-inbox",
            }
            if assistant_policy.personal(viewer, workspace, request):
                allowed &= {"/my-work", "/daily-report", "/leave-requests", "/workflow-inbox"}
            document = navigation_payload(request, workspace)
            return {
                **base,
                "status": "ok",
                "intent": spec.intent,
                "answer_fa": title,
                "links": [
                    {"label": item["label"], "to": item["to"]}
                    for category in document["categories"]
                    for item in category["items"]
                    if item["path"] in allowed
                ],
            }
        result = _run(workspace, request, spec, now, page)
    except (QueryError, PermissionDenied, ValidationError, reports.TooLarge, OperationalError) as error:
        status, message = _failure(error)
        if isinstance(error, PermissionDenied) and assistant_policy.personal(viewer, workspace, request):
            message = "دستیار شخصی فقط اطلاعات و اقدام‌های مرتبط با خودتان را بررسی می‌کند."
        logger.info(
            "assistant_query workspace=%s actor=%s status=%s request_id=%s", workspace.id, viewer.id, status, request_id
        )
        suggestions = []
        if isinstance(error, QueryError) and "فقط برای مشاهده" not in str(error):
            keys = suggested_intents(question, limit=len(INTENTS))
            allowed = {item["intent"]: item for item in capabilities(workspace, request)}
            suggestions = [allowed[key] for key in keys if key in allowed][:5] or list(allowed.values())[:5]
        return {**base, "status": status, "answer_fa": message, "capabilities": suggestions}
    logger.info(
        "assistant_query workspace=%s actor=%s intent=%s status=ok request_id=%s",
        workspace.id,
        viewer.id,
        spec.intent,
        request_id,
    )
    unit = "ردیف"
    if spec.intent == "portal.feedback":
        unit = "از ۵"
    elif spec.intent in {"support.duration", "daily.estimated_effort", *AVERAGES}:
        unit = "دقیقه"
    elif spec.intent == "quotes.amounts":
        unit = "ریال"
    elif spec.intent in METRIC_FIELDS:
        unit = "مورد"
    method = METHODS.get(spec.intent, result["aggregates"][-1]["method"])
    limitations = ["شمارش محدود به رکوردهای قابل مشاهده است."]
    if intent.source=='people_activity':
        limitations.append('این داده تعداد فعالیت‌های ثبت‌شده را مقایسه می‌کند؛ حجم و سختی کار، حضور و کارهای ثبت‌نشده در آن سنجیده نمی‌شوند.')
    if intent.source == "ticket_ranking":
        limitations.append(assistant_ranking.method(spec))
    group = spec.group or DEFAULT_GROUPS.get(spec.intent)
    if group and sum(group["count"] for group in result["groups"]) < result["total"]:
        limitations.append(f"نمایش گروه‌ها به {reports.MAX_GROUPS} گروه اول محدود است.")
    if intent.source == "completed":
        limitations.append("وضعیت فعلی کار ملاک است و بازگشایی‌ها در این شاخص شمرده نمی‌شوند.")
    return {
        **base,
        "status": "ok" if result["total"] else "no_data",
        "intent": spec.intent,
        "answer_fa": title if result['total'] else f"{title} در این دامنه یافت نشد.",
        "scope": result["scope"],
        "range": result["range"],
        "context": context_token(workspace, viewer, spec),
        "metrics": [
            {
                "key": spec.intent,
                "label": title,
                "value": str(result["aggregates"][-1]["value"])
                if spec.intent == "quotes.amounts" and result["total"]
                else result["aggregates"][-1]["value"],
                "method": method,
                "status": "ok",
                "unit": unit,
            }
        ],
        "table": {key: result[key] for key in ("columns", "rows", "total", "page", "pages")},
        "chart": [
            {"label": " / ".join(str(key["value"]) for key in group["keys"]), "count": group["count"]}
            for group in result["groups"]
        ],
        "chart_kind": "line" if group == "day" else "bar",
        "followups": ["فقط فوری‌ها", "به تفکیک اولویت"] if intent.source in {"tickets", "deadlines"} else [],
        "limitations": limitations,
        "can_export": has_permission(viewer, workspace, "Report.Export", request=request),
    }
