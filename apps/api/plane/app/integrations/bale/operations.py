"""Trusted Bale channel context and bounded projections of the existing domain APIs."""
from datetime import datetime, time, timedelta
from types import SimpleNamespace

from django.http import QueryDict
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from plane.app.services import daily_reports, leave_requests, work_calendar_actions
from plane.app.services.access_control import has_permission
from plane.app.services.entity_legacy import mask_native_response
from plane.app.services.work_calendar import calendar_zone, local_today
from plane.app.views.workspace.task_table import TaskTableEndpoint
from plane.app.views.workspace.work_calendar import WorkCalendarEndpoint
from plane.db.models import WorkEvent
from plane.utils.work_statuses import WORK_STATUSES
from .binding import workspace_config
from .presentation import display_date, display_moment, number, plain

PAGE_SIZE = 10
TASK_TEAM_PERMISSIONS = ("Issue.ViewAll", "Issue.ViewUnprojected", "Issue.ViewManagedProjects")
REPORT_TEAM_PERMISSIONS = ("DailyReport.Team.View", "Report.ViewAll")
WORK_LABELS = {code: title for code, title, _category in WORK_STATUSES}


class Context:
    def __init__(self, binding):
        self.binding = binding
        self.user = binding.user
        self.workspace = binding.workspace
        self.query_params = self.GET = QueryDict("")
        self.path = f"/api/workspaces/{self.workspace.slug}/"
        self.method = "GET"
        self.META = {}
        self.headers = {}
        self.source = "bale"

    def can(self, code):
        return has_permission(self.user, self.workspace, code, request=self)

    def require(self, code):
        if not self.can(code):
            raise PermissionDenied("مجوز این عملیات را در سامانه ندارید.")

    @property
    def details(self):
        settings = workspace_config(self.workspace)
        return bool(settings and settings.share_details)

    @property
    def today(self):
        return local_today(self.workspace)


def can_view_team_tasks(ctx):
    return ctx.can("Issue.View") and any(ctx.can(code) for code in TASK_TEAM_PERMISSIONS)


def can_view_team_reports(ctx):
    return any(ctx.can(code) for code in REPORT_TEAM_PERMISSIONS)


def tasks(ctx, day, scope, page, *, record_id=None, specific_day=False, audience="mine"):
    ctx.require("Issue.View")
    if audience not in {"mine", "all"}:
        raise ValidationError("دامنهٔ کارها معتبر نیست.")
    if audience == "all" and not can_view_team_tasks(ctx):
        raise PermissionDenied("مجوز مشاهدهٔ کارهای دیگران را ندارید.")
    tabs = {"today": "all", "active": "in_progress", "overdue": "overdue", "sent": "all",
            "completed": "closed", "all": "all"}
    if scope not in tabs:
        raise ValidationError("گروه کار معتبر نیست.")
    if scope == "overdue" and day != ctx.today:
        raise ValidationError("عقب‌افتادگی جاری فقط برای امروز قابل مشاهده است.")
    zone = calendar_zone(ctx.workspace)
    start = datetime.combine(day, time.min, zone)
    end = start + timedelta(days=1)
    query = QueryDict("", mutable=True)
    query.update({
        "tabs": "unified", "view": audience, "tab": tabs[scope], "today": day.isoformat(),
        "page": str(page), "page_size": str(PAGE_SIZE), "include_counts": "false",
    })
    context = SimpleNamespace(
        user=ctx.user, query_params=query, GET=query, path=ctx.path + "tasks/table/",
        method="GET", META={}, headers={}, source="bale",
    )
    response = TaskTableEndpoint.query_table(
        context, ctx.workspace.slug, personal_filter=(scope, start, end, specific_day), record_id=record_id
    )
    mask_native_response(context, response)
    return response.data


def public_task(result, details):
    item = result["item"]
    state = item.get("state_detail") or {}
    status = state.get("name") or WORK_LABELS.get(item.get("status"), item.get("status")) or "—"
    ref = plain(item.get("work_number") or item.get("sequence_id"), 32)
    name = plain(item.get("name"), 75)
    if not details:
        return " · ".join(part for part in (ref, name, status) if part)
    project = item.get("project_detail") or item.get("project_context") or {}
    deadline = item.get("target_date")
    return " · ".join(part for part in (
        ref, name, plain(status, 35), plain(item.get("priority"), 15),
        display_date(deadline) if deadline else "", plain(project.get("name"), 45),
    ) if part)


def calendar(ctx, start, end):
    work_calendar_actions.member_user(ctx.workspace, ctx.user.id)
    return WorkCalendarEndpoint.calendar_payload(ctx, ctx.workspace, ctx.user, start, end)


def event_for(ctx, identifier, *, manage=False):
    events = work_calendar_actions.visible_events(WorkEvent.objects.all(), ctx.user, ctx.workspace)
    event = work_calendar_actions.event_details_rows(events).filter(pk=identifier).first()
    if not event or not work_calendar_actions.can_view_event_details(ctx.user, event, ctx.workspace, ctx):
        raise NotFound("رویداد در دسترس نیست.")
    if manage and not work_calendar_actions.can_manage_event(ctx.user, event, ctx.workspace, ctx):
        raise PermissionDenied("ویرایش این رویداد در دسترس شما نیست.")
    return event


def event_line(event, details):
    if event["restricted"]:
        return "بازهٔ مشغول"
    title = plain(event.get("title"), 80) if details else "رویداد"
    start = event["starts_at"]
    end = event["ends_at"]
    if event["all_day"]:
        end = (datetime.fromisoformat(end) - timedelta(days=1)).isoformat()
    return f"{title} · {display_moment(start, event['all_day'])} تا {display_moment(end, event['all_day'])}"


def report(ctx, day):
    return daily_reports.day_payload(ctx.workspace, ctx.user, ctx.user, day, ctx)


def team_reports(ctx, day, page):
    context = Context(ctx.binding)
    query = QueryDict("", mutable=True)
    query.update({"page": str(page), "page_size": str(PAGE_SIZE)})
    context.query_params = context.GET = query
    return daily_reports.team_day(ctx.workspace, ctx.user, day, context)


def person_report(ctx, identifier, day):
    person = daily_reports.resolve_person(ctx.user, ctx.workspace, identifier, ctx)
    if person.pk == ctx.user.pk:
        raise NotFound("گزارش شخصی را از بخش گزارش من باز کنید.")
    return daily_reports.day_payload(ctx.workspace, ctx.user, person, day, ctx)


def report_items(payload):
    rows = (payload["report"] or {}).get("items", [])
    # The service preserves hidden items separately when it rebuilds a report.
    return [{
        "kind": row["kind"], "text": row["text"], "needs_help": row["needs_help"],
        "issue_id": (row.get("issue") or {}).get("id"),
        "project_id": (row.get("project") or {}).get("id"),
        "effort_minutes": row.get("effort_minutes"),
        "start_time": row.get("start_time"), "end_time": row.get("end_time"),
        "source_kind": row.get("source_kind", ""), "source_id": row.get("source_id", ""),
    } for row in rows if not (row.get("issue") or {}).get("hidden")]


def report_line(item, position, details):
    title = daily_reports.KIND_TITLES.get(item["kind"], item["kind"])
    parts = [f"{number(position)}. {title}"]
    if details and item.get("text"):
        parts.append(plain(item["text"], 64))
    if item.get("start_time") and item.get("end_time"):
        parts.append(f"{item['start_time']} تا {item['end_time']}")
    return " · ".join(parts)


def leave_for(ctx, identifier, *, allow_admin=False):
    row = leave_requests.get_request(ctx.workspace, identifier)
    leave_requests.require_view(ctx.user, row, ctx)
    if row.requester_id != ctx.user.id and not (allow_admin and ctx.can("LeaveRequest.ViewAll")):
        raise NotFound("درخواست شخصی مرخصی پیدا نشد.")
    return row
