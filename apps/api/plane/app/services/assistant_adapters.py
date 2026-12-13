"""Assistant report projections. Only selected columns can reach the conversation."""

import re
from dataclasses import replace
from datetime import timedelta
from uuid import UUID

from plane.db.models import Project
from . import assistant_activity, assistant_search, assistant_domains, report_sources as reports
from . import daily_reports, support_activities
from .access_control import has_permission
from .assistant_query import QueryError, TICKET_SOURCES, normalize
from .project_visibility import visible_projects
from .report_connected import PORTAL_PERMISSIONS, build_projects, build_records
from .ticket_core import category_of, deadline_states, planned_end


PROJECTIONS = {
    "projects": ("name", "identifier", "tasks", "open", "done"),
    "daily_reports": ("date", "person", "status", "submitted_at", "blocker_count", "help_count", "next_step_count"),
    "daily_items": ("date", "person", "kind", "text", "needs_help", "ticket", "estimated_minutes"),
    "team_schedule": ("date", "person", "hours", "work_mode", "meetings", "missions"),
    "leave": ("number", "person", "mode", "period", "duration", "status"),
    "extensions": ("ticket_number", "ticket_title", "status", "created_at", "requested_target_at"),
    "portal": ("number", "title", "stage", "created_at"),
    "support": ("kind", "starts_at", "ends_at", "minutes"),
    "records": ("entity", "number", "title", "updated_at"),
    "directory": ("entity", "number", "title", "updated_at"),
}
DAILY_DETAILS = {"daily.blockers": "blockers", "daily.help": "help", "daily.next_steps": "next_steps"}
REQUIREMENTS = {
    "projects": ("Project.View",),
    "portal": PORTAL_PERMISSIONS,
    "support": ("Issue.Edit", "Report.Team.View", "Report.ViewAll"),
    "routing_queue": ("Routing.Queue.View",),
    "routing_sent": ("Issue.View",),
    "routing_responses": ("Issue.View",),
    "workflow": ("Workflow.View",),
    "quotes": ("Quote.Manage",),
    "org_units": ("OrganizationUnit.View",),
    'people_activity': ('Issue.View',),
    "ticket_ranking": ("Issue.View",),
    "feedback": ("Portal.Feedback.View",),
}
EMAIL = re.compile(r"[^\s<>]+@[^\s<>]+")


def source_allowed(intent, viewer, workspace, request=None):
    from .assistant_policy import PERSONAL_TITLES, is_admin
    if not is_admin(viewer, workspace, request) and intent.key not in PERSONAL_TITLES:
        return False
    codes = REQUIREMENTS.get(intent.source)
    if intent.key == "workflow.inbox":
        codes = ("Workflow.View", "Dashboard.Personal.Manage")
    if intent.source in TICKET_SOURCES | {"extensions", "customer_tickets", "ticket_events", "ticket_delay"}:
        codes = ("Issue.View",)
    return not codes or any(has_permission(viewer, workspace, code, request=request) for code in codes)


def redact_contact_labels(source, columns):
    person_keys = [key for key in columns if source.field(key).type == "person"]
    if not person_keys:
        return source

    def build(ctx):
        rows = source.build(ctx)
        for row in rows:
            for key in person_keys:
                person = row.get(key)
                if person and EMAIL.search(person["name"]):
                    row[key] = {**person, "name": "کاربر بدون نام"}
        return rows

    return replace(source, build=build)


def projects_for(workspace, viewer, request):
    rows = Project.objects.filter(workspace=workspace)
    if not has_permission(viewer, workspace, "Project.View", request=request):
        return rows.none()
    rows = visible_projects(rows, viewer, workspace.slug)
    from .assistant_policy import personal
    if personal(viewer, workspace, request):
        rows = rows.filter(project_projectmember__member=viewer, project_projectmember__is_active=True).distinct()
    return rows


def resolve_project(workspace, viewer, request, query):
    rows = projects_for(workspace, viewer, request)
    try:
        uid = UUID(query)
    except ValueError:
        uid = None
    if uid:
        if rows.filter(pk=uid).exists():
            return uid
        raise QueryError("در محدودهٔ دسترسی شما یافت نشد.", "no_data")
    limit = daily_reports.policy(workspace)["sync_row_limit"]
    matches = []
    for index, (pk, title, code) in enumerate(rows.values_list("id", "name", "identifier")[: limit + 1]):
        if index == limit:
            raise QueryError("فهرست پروژه‌های قابل جست‌وجو بزرگ است.", "too_large")
        if query in {normalize(title), normalize(code)}:
            matches.append(pk)
    if len(matches) > 1:
        raise QueryError("نام پروژه یکتا نیست. شناسهٔ پروژه را در گیومه وارد کنید.")
    if not matches:
        raise QueryError("در محدودهٔ دسترسی شما یافت نشد.", "no_data")
    return matches[0]


def _ticket_uuid(ticket):
    try:
        return UUID(ticket)
    except ValueError:
        return None


def _matching_tickets(ctx, rows, ticket):
    if not ticket:
        return ctx.cap(rows)
    if uid := _ticket_uuid(ticket):
        issues = ctx.cap(rows.filter(pk=uid))
    else:
        issues = ctx.cap(rows)
        numbers = reports._ticket_numbers(ctx.workspace, [issue.id for issue in issues])
        issues = [issue for issue in issues if normalize(str(reports._number(numbers, issue))) == ticket]
    if not issues:
        raise QueryError("تیکت در محدودهٔ دسترسی شما پیدا نشد.", "no_data")
    if len(issues) > 1:
        raise QueryError("شمارهٔ تیکت یکتا نیست. شناسهٔ کامل یا پروژه را مشخص کنید.")
    return issues


def _minutes(start, end):
    return int((end - start).total_seconds() // 60) if start and end and end >= start else None


def ticket_source(intent, spec, project_id, show_project):
    source_code = intent.source
    date_field = {"created": "created_at", "completed": "completed_at"}.get(source_code)
    date_label = {"created": "زمان ثبت", "completed": "زمان بسته‌شدن"}.get(source_code, "")
    uses_deadline = source_code == "deadlines"
    fields = (
        *reports.MY_WORK.fields,
        reports.Field("has_assignee", "دارای مسئول", "bool"),
        reports.Field("day", "روز", "date", group=True),
        reports.Field("issue_type", "نوع تیکت", "text", group=True),
        reports.Field("age_days", "سن از زمان ثبت (روز)", "number", agg=True),
        reports.Field("wait_minutes", "انتظار تا شروع موعد (دقیقه)", "number", agg=True),
        reports.Field("resolution_minutes", "زمان تقویمی رسیدگی (دقیقه)", "number", agg=True),
        reports.Field("target_minutes", "مدت هدف (دقیقه کاری)", "number"),
        reports.Field(
            "deadline_state",
            "وضعیت موعد",
            "choice",
            group=True,
            choices={**reports.DEADLINE_LABELS, "no_target": "بدون موعد معتبر"},
        ),
    )
    columns = ["number", "title", "category", "priority", "assignee"]
    if show_project:
        columns.append("project")
    columns += ["deadline_state", "target_at"] if uses_deadline else [date_field or "updated_at"]
    extra = {
        "tickets.deadline_detail": "target_minutes",
        "tickets.aging": "age_days",
        "tickets.wait_time": "wait_minutes",
        "tickets.resolution_time": "resolution_minutes",
        "tickets.by_type": "issue_type",
    }
    if intent.key in extra:
        columns.append(extra[intent.key])

    def build(ctx):
        rows = (
            reports._tickets(ctx, date_field)
            .select_related("workspace")
            .defer("description_html", "description_stripped", "description_binary")
        )
        if project_id:
            rows = rows.filter(project_id=project_id)
        if date_field == "completed_at":
            rows = rows.filter(completed_at__isnull=False)
        if intent.key == "tickets.stale":
            from .ticket_core import open_q

            rows = rows.filter(open_q(), updated_at__lt=ctx.now - timedelta(days=7))
        issues = _matching_tickets(ctx, rows, spec.ticket)
        ids = [row.id for row in issues]
        numbers = reports._ticket_numbers(ctx.workspace, ids)
        assignees = reports._assignees(ids)
        projects = (
            dict(
                projects_for(ctx.workspace, ctx.viewer, ctx.request)
                .filter(id__in={row.project_id for row in issues if row.project_id})
                .values_list("id", "name")
            )
            if show_project
            else {}
        )
        states = deadline_states(issues, ctx.workspace, ctx.now) if uses_deadline else {}
        result = []
        for issue in issues:
            people = assignees.get(issue.id, [])
            moment = getattr(issue, date_field) if date_field else None
            result.append(
                {
                    "number": reports._number(numbers, issue),
                    "title": issue.name,
                    "category": category_of(issue),
                    "assignee": reports._person(people[0]) if people else None,
                    "priority": issue.priority or "none",
                    "has_assignee": bool(people),
                    "project": projects.get(issue.project_id),
                    "kind": "project" if issue.project_id else "standalone",
                    "issue_type": issue.type.name if issue.type_id else "",
                    "age_days": (ctx.now - issue.created_at).days,
                    "wait_minutes": _minutes(issue.created_at, issue.target_started_at),
                    "resolution_minutes": _minutes(issue.created_at, issue.completed_at),
                    "day": moment.astimezone(ctx.zone).date() if moment else None,
                    "created_at": issue.created_at,
                    "updated_at": issue.updated_at,
                    "completed_at": issue.completed_at,
                    "deadline_state": states.get(issue.id, "no_target"),
                    "target_at": planned_end(issue) if uses_deadline else None,
                    "target_minutes": issue.target_minutes or (issue.type.target_minutes if issue.type_id else None),
                    "_link": f"/edit/ticket/{issue.id}",
                }
            )
        return result

    return replace(
        reports.MY_WORK,
        code="assistant_tickets",
        fields=fields,
        build=build,
        date_field=date_field,
        date_label=date_label,
        default={
            "columns": columns,
            "sort": [
                {
                    "field": "target_at" if uses_deadline else date_field or "updated_at",
                    "dir": "asc" if uses_deadline else "desc",
                }
            ],
        },
    )


def portal_source():
    source = reports.SOURCES["portal_requests"]

    def build(ctx):
        issues = ctx.cap(reports._tickets(ctx, "created_at").filter(portal_account__isnull=False))
        numbers = reports._ticket_numbers(ctx.workspace, [issue.id for issue in issues])
        return [
            {
                "number": reports._number(numbers, issue),
                "title": issue.name,
                "stage": issue.portal_stage,
                "category": category_of(issue),
                "created_at": issue.created_at,
                "_link": f"/edit/ticket/{issue.id}",
            }
            for issue in issues
        ]

    return replace(source, build=build)


def daily_source():
    source = reports.SOURCES["daily_reports"]

    def build(ctx):
        policy = daily_reports.policy(ctx.workspace)
        rows = source.build(ctx)
        deadlines = {
            day: daily_reports.deadline_of(ctx.workspace, day, policy) for day in {row["date"] for row in rows}
        }
        for row in rows:
            row["past_deadline"] = ctx.now > deadlines[row["date"]]
            if row["status"] not in {"submitted", "late"}:
                for field in ("blocker_count", "help_count", "next_step_count"):
                    row[field] = None
        return rows

    return replace(source, fields=[*source.fields, reports.Field("past_deadline", "مهلت گذشته", "bool")], build=build)


def daily_items_source(spec):
    source = reports.SOURCES["daily_report_items"]

    def build(ctx):
        rows = [row for row in source.build(ctx) if row["status"] in {"submitted", "late"}]
        if spec.keyword:
            rows = [row for row in rows if spec.keyword in normalize(row["text"])]
        return rows

    fields = [replace(field, agg=True) if field.key == "estimated_minutes" else field for field in source.fields]
    return replace(source, build=build, fields=fields)


def support_source(spec):
    def build(ctx):
        start, end = ctx.moment_range()
        rows = (
            support_activities.visible_rows(ctx.workspace, ctx.viewer, ctx.request, scope=ctx.scope)
            .filter(starts_at__gte=start, starts_at__lt=end)
            .order_by("-starts_at", "id")
        )
        if spec.ticket:
            visible = reports.ticket_rows(ctx.viewer, ctx.workspace, ctx.scope, ctx.request).filter(
                pk__in=rows.exclude(issue_id__isnull=True).values("issue_id")
            )
            matching = _matching_tickets(ctx, visible, spec.ticket)
            rows = rows.filter(issue_id=matching[0].id)
        return [
            {
                "kind": row.kind,
                "starts_at": row.starts_at,
                "ends_at": row.ends_at,
                "day": row.starts_at.astimezone(ctx.zone).date(),
                "minutes": row.duration_minutes,
                "_link": f"/edit/ticket/{row.issue_id}" if row.issue_id else "/support-activities",
            }
            for row in ctx.cap(rows)
        ]

    return reports.Source(
        "assistant_support",
        "فعالیت پشتیبانی",
        "بازه‌های تأییدشدهٔ ثبت‌شده",
        [
            reports.Field("kind", "نوع فعالیت", "choice", choices=support_activities.KIND_TITLES, group=True),
            reports.Field("day", "روز فعالیت", "date", group=True),
            reports.Field("starts_at", "زمان شروع", "datetime"),
            reports.Field("ends_at", "زمان پایان", "datetime"),
            reports.Field("minutes", "مدت (دقیقه)", "number", agg=True),
        ],
        build,
        {"sort": [{"field": "starts_at", "dir": "desc"}]},
        date_field="starts_at",
        date_label="زمان شروع",
        range_required=True,
    )


def directory_source(intent, spec):
    source = reports.SOURCES["records"]
    entity_codes = {
        "customers.list": ("customer", "customers"),
        "contacts.list": ("contact", "contacts"),
        "entities.query": (spec.entity,),
    }[intent]

    def build(ctx):
        rows = build_records(ctx, entity_codes=entity_codes)
        if spec.keyword:
            return [row for row in rows if spec.keyword in normalize(row["title"])]
        return rows

    return replace(source, build=build)


def adapter(intent, spec, workspace, viewer, request):
    code = intent.source
    if code == "ticket_ranking":
        from . import assistant_ranking
        from .assistant_analysis import validate_rank
        from rest_framework.exceptions import PermissionDenied

        validate_rank(spec)
        if spec.dimension == "project" and not has_permission(viewer, workspace, "Project.View", request=request):
            raise PermissionDenied()
        project_id = resolve_project(workspace, viewer, request, spec.project) if spec.project else None
        source = assistant_ranking.source(spec, project_id)
        return source, source.default["columns"], source.default["sort"]
    if code in TICKET_SOURCES:
        project_id = resolve_project(workspace, viewer, request, spec.project) if spec.project else None
        show_project = has_permission(viewer, workspace, "Project.View", request=request)
        if spec.group == "project" and not show_project:
            raise QueryError("گروه‌بندی پروژه در محدودهٔ دسترسی شما در دسترس نیست.", "forbidden")
        if intent.key == "projects.attention" and not show_project:
            raise QueryError("برای گروه‌بندی پروژه، مجوز مشاهدهٔ پروژه لازم است.", "forbidden")
        source = ticket_source(intent, spec, project_id, show_project)
        return source, source.default["columns"], source.default["sort"]
    custom = {
        "portal": portal_source,
        "daily_reports": daily_source,
        "daily_items": lambda: daily_items_source(spec),
        "support": lambda: support_source(spec),
        "routing_queue": assistant_domains.queue_source,
        "routing_sent": assistant_domains.sent_source,
        "routing_responses": lambda: assistant_domains.responses_source(intent.key),
        "workflow": lambda: assistant_domains.workflow_source(intent.key),
        "quotes": assistant_domains.quote_source,
        "correspondence": assistant_domains.correspondence_source,
        "saved": assistant_domains.saved_source,
        "notifications": assistant_domains.notifications_source,
        "org_units": assistant_domains.units_source,
        "org_roles": assistant_domains.roles_source,
        "directory": lambda: directory_source(intent.key, spec),
        'people_activity': assistant_activity.source,
        'global_search': lambda:assistant_search.source(spec.keyword),
        "customer_tickets": assistant_domains.customer_ticket_source,
        "feedback": lambda: assistant_domains.feedback_source(intent.key),
        "ticket_events": assistant_domains.reopened_source,
        "ticket_delay": lambda: assistant_domains.delay_source(spec.ticket, _matching_tickets),
    }
    source = custom[code]() if code in custom else reports.SOURCES[code]
    columns = list(PROJECTIONS.get(code) or source.default["columns"])
    if intent.key == "schedule.resolved":
        columns.append("schedule_source")
    if intent.key == "schedule.self_declared":
        columns.append("presence_type")
    if code == "projects":
        project_id = resolve_project(workspace, viewer, request, spec.project) if spec.project else None

        def summarize_projects(ctx):
            rows = build_projects(ctx, project_id=project_id)
            for row in rows:
                row["completion_ratio"] = round(100 * row["done"] / row["tasks"], 1) if row["tasks"] else None
            return rows

        if intent.key in {"projects.summary", "projects.completion_ratio"}:
            columns.append("completion_ratio")
        source = replace(
            source,
            build=summarize_projects,
            fields=[
                *source.fields,
                reports.Field("completion_ratio", "درصد کارهای پایان‌یافته", "number"),
            ],
        )
    if detail := DAILY_DETAILS.get(intent.key):
        columns.append(detail)
    return source, columns, source.default.get("sort", [])
