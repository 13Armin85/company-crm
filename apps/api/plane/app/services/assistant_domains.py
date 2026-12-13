"""Permission-scoped projections for workflow, queue, correspondence and saved data."""

from datetime import date, timedelta
from decimal import Decimal

from django.db.models import CharField, Exists, OuterRef, Q, Subquery
from django.db.models.fields.json import KeyTextTransform
from django.db.models.functions import Cast
from django.conf import settings

from plane.db.models import (
    EntityEvent,
    EntityRecord,
    EntityType,
    Issue,
    IssueAssignee,
    Notification,
    OrganizationRole,
    OrganizationUnit,
    TicketRoutingDecision,
    WorkflowInstance,
    WorkflowStepRun,
    WorkflowDelayReport,
)
from . import leave_requests, quotes, report_sources as report, saved_reports, workflow_engine
from .access_control import delegation_context, has_permission
from .entity_records import permission, record_queryset
from .entity_schema import role_ids
from .report_scope import visible_ticket_ids
from .portal_requests import can_give_feedback
from .ticket_routing import visible_role_queue
from .ticket_core import category_of, deadline_states
from .work_calendar import local_today


def _source(code, title, columns, build, sort, date_field=""):
    return report.Source(
        code=f"assistant_{code}",
        title=title,
        description=title,
        fields=columns,
        build=build,
        default={
            "columns": [column.key for column in columns if not column.key.startswith("has_")],
            "sort": [{"field": sort, "dir": "desc"}],
        },
        date_field=date_field,
        date_label="زمان ثبت" if date_field else "",
    )


def _date_filter(ctx, rows, field):
    if not ctx.date_from:
        return rows
    start, end = ctx.moment_range()
    return rows.filter(**{f"{field}__gte": start, f"{field}__lt": end})


def _ticket_rows(ctx, rows, *, linked=False):
    issues = [row.issue if linked else row for row in rows]
    numbers = report._ticket_numbers(ctx.workspace, [issue.id for issue in issues])
    return [
        {"number": report._number(numbers, issue), "title": issue.name, "_link": f"/edit/ticket/{issue.id}"}
        for issue in issues
    ]


def queue_source():
    def build(ctx):
        rows = ctx.cap(visible_role_queue(ctx.workspace.slug, ctx.viewer, ctx.request).order_by("created_at", "id"))
        data = _ticket_rows(ctx, rows, linked=True)
        return [
            {**item, "queued_at": row.created_at, "role": row.required_role.name if row.required_role else ""}
            for item, row in zip(data, rows, strict=True)
        ]

    return _source(
        "routing_queue",
        "صف ارجاع",
        [
            report.Field("number", "شماره", "text"),
            report.Field("title", "کار", "text"),
            report.Field("queued_at", "زمان ورود به صف", "datetime"),
            report.Field("role", "نقش مسئول", "text"),
        ],
        build,
        "queued_at",
    )


def sent_source():
    def build(ctx):
        viewer = ctx.viewer
        visible = visible_ticket_ids(viewer, ctx.workspace, ctx.request)
        sent = TicketRoutingDecision.objects.filter(
            issue_id=OuterRef("pk"),
            outcome=TicketRoutingDecision.Outcome.REFERRED,
            referred_by=viewer,
        ).order_by("-created_at")
        reassigned = IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee=viewer)
        rows = ctx.cap(
            Issue.objects.filter(
                workspace=ctx.workspace,
                id__in=visible,
                project__deleted_at__isnull=True,
            )
            .filter(Exists(sent), ~Exists(reassigned))
            .exclude(assignee=viewer)
            .annotate(last_referral=Subquery(sent.values("created_at")[:1]))
            .order_by("-last_referral", "id")
        )
        return [
            {**item, "referred_at": row.last_referral} for item, row in zip(_ticket_rows(ctx, rows), rows, strict=True)
        ]

    return _source(
        "routing_sent",
        "ارجاع‌های ارسالی",
        [
            report.Field("number", "شماره", "text"),
            report.Field("title", "کار", "text"),
            report.Field("referred_at", "آخرین ارجاع شما", "datetime"),
        ],
        build,
        "referred_at",
    )


def responses_source(intent):
    def build(ctx):
        visible = visible_ticket_ids(ctx.viewer, ctx.workspace, ctx.request)
        rows = TicketRoutingDecision.objects.filter(
            issue_id__in=visible, outcome=TicketRoutingDecision.Outcome.REFERRED
        )
        if intent == "routing.received":
            rows = rows.filter(assigned_user=ctx.viewer)
        else:
            rows = rows.filter(Q(assigned_user=ctx.viewer) | Q(referred_by=ctx.viewer), responded_at__isnull=False)
        records = ctx.cap(_date_filter(ctx, rows, "responded_at").select_related("issue").order_by("-created_at", "id"))
        return [
            {**item, "response": row.response, "created_at": row.created_at, "responded_at": row.responded_at}
            for item, row in zip(_ticket_rows(ctx, records, linked=True), records, strict=True)
        ]

    return _source(
        "routing_responses",
        "تصمیم‌های ارجاع",
        [
            report.Field("number", "شماره", "text"),
            report.Field("title", "کار", "text"),
            report.Field("response", "وضعیت پذیرش", "choice", choices=dict(TicketRoutingDecision.Response.choices)),
            report.Field("created_at", "زمان ارجاع", "datetime"),
            report.Field("responded_at", "زمان پاسخ", "datetime"),
        ],
        build,
        "created_at",
        "responded_at",
    )


def _workflow_record_links(ctx, instances):
    """Intersect workflow permission with underlying record access before returning metadata."""
    keys, result = {}, {}
    for instance in instances:
        group = keys.setdefault(instance.entity_id, (instance.entity, set()))
        group[1].add(instance.record_id)
    ticket_ids = visible_ticket_ids(ctx.viewer, ctx.workspace, ctx.request)
    for entity, ids in keys.values():
        if entity.workspace_id != ctx.workspace.id or not entity.is_active:
            continue
        if entity.adapter in {"ticket", "task"}:
            allowed = Issue.objects.filter(pk__in=ids).filter(pk__in=ticket_ids).values_list("pk", flat=True)
            prefix = "/edit/ticket"
        elif entity.adapter == "leave_request":
            allowed = (
                leave_requests.visible_queryset(ctx.viewer, ctx.workspace, ctx.request)
                .filter(pk__in=ids)
                .values_list("pk", flat=True)
            )
            prefix = "/leave-requests"
        elif not entity.adapter and permission(entity, ctx.viewer, "view", ctx.request):
            allowed = (
                record_queryset(entity, ctx.viewer, ctx.request)
                .filter(pk__in=ids, is_active=True)
                .values_list("pk", flat=True)
            )
            prefix = f"/entities/{entity.code}"
        else:
            continue
        for pk in allowed:
            result[entity.id, pk] = f"{prefix}/{pk}"
    return result


def workflow_source(intent):
    def build(ctx):
        rows = WorkflowInstance.objects.filter(workspace=ctx.workspace, status__in=["running", "error"])
        if intent == "workflow.errors":
            rows = rows.filter(status="error")
        else:
            rows = rows.filter(status="running")
        if intent == "workflow.inbox":
            delegates = {
                item["manager_id"]
                for item in delegation_context(ctx.workspace, ctx.now).values()
                if item["user_id"] == ctx.viewer.id
            }
            from .assistant_policy import personal
            if personal(ctx.viewer, ctx.workspace, ctx.request):
                delegates = set()
            rows = rows.filter(
                Q(step_runs__assignee_id__in={ctx.viewer.id, *delegates})
                | Q(step_runs__assignee__isnull=True, step_runs__candidate_ids__contains=[str(ctx.viewer.id)]),
                step_runs__status="active",
                step_runs__deleted_at__isnull=True,
            ).distinct()
        elif not ctx.scope.all_people:
            rows = rows.filter(
                Q(subject_id__in=ctx.scope.user_ids) | Q(step_runs__assignee_id__in=ctx.scope.user_ids)
            ).distinct()
        instances = ctx.cap(
            rows.select_related("workspace", "definition", "entity", "version", "subject")
            .prefetch_related("step_runs")
            .order_by("-created_at", "id")
        )
        links = _workflow_record_links(ctx, instances)
        result = []
        for instance in instances:
            link = links.get((instance.entity_id, instance.record_id))
            if not link or not workflow_engine.can_view_instance(ctx.viewer, instance, ctx.request):
                continue
            active = next(
                (row for row in instance.step_runs.all() if row.status == WorkflowStepRun.Status.ACTIVE), None
            )
            target = active.target_at if active else None
            late = bool(target and not active.paused_at and ctx.now > target)
            result.append(
                {
                    "process": instance.definition.title,
                    "step": active.step_title if active else "",
                    "version": instance.version.number,
                    "state": instance.status,
                    "target": target,
                    "since": active.entered_at if active else instance.created_at,
                    "late": late,
                    "paused": bool(active and active.paused_at),
                    "_link": link,
                }
            )
        return result

    return _source(
        "workflow",
        "گردش‌کار",
        [
            report.Field("process", "فرایند", "text"),
            report.Field("step", "مرحله", "text"),
            report.Field("version", "نسخه", "number"),
            report.Field("state", "وضعیت", "choice", choices=dict(WorkflowInstance.Status.choices)),
            report.Field("since", "از زمان", "datetime"),
            report.Field("target", "موعد", "datetime"),
            report.Field("late", "دیرکرد", "bool"),
            report.Field("paused", "توقف", "bool"),
        ],
        build,
        "since",
    )


def quote_source():
    def build(ctx):
        visible = report.ticket_rows(ctx.viewer, ctx.workspace, ctx.scope, ctx.request).filter(
            portal_account__isnull=False
        )
        ids = visible.annotate(public_id=Cast("id", CharField())).values("public_id")
        rows = ctx.cap(
            EntityRecord.objects.annotate(ticket_key=KeyTextTransform("quote_ticket", "data"))
            .filter(
                workspace=ctx.workspace,
                entity__code=quotes.CODE,
                entity__parent__isnull=True,
                is_active=True,
                ticket_key__in=ids,
            )
            .order_by("ticket_key", "-created_at", "-id")
            .distinct("ticket_key")
        )
        today = local_today(ctx.workspace, ctx.now)
        issues = visible.in_bulk([row.data["quote_ticket"] for row in rows])
        numbers = report._ticket_numbers(ctx.workspace, list(issues))
        normalized = {str(key): issue for key, issue in issues.items()}
        result = []
        for row in rows:
            data = row.data
            issue = normalized.get(data["quote_ticket"])
            if not issue:
                continue
            valid_until = date.fromisoformat(data["quote_valid_until"]) if data.get("quote_valid_until") else None
            result.append(
                {
                    "number": report._number(numbers, issue),
                    "title": issue.name,
                    "version": data.get("quote_version"),
                    "status": data.get("quote_status"),
                    "amount": Decimal(data["quote_amount"]) if data.get("quote_amount") is not None else None,
                    "until": valid_until,
                    "expiring": bool(valid_until and valid_until <= today + timedelta(days=7)),
                    "created_at": row.created_at,
                    "_link": f"/edit/ticket/{issue.id}",
                }
            )
        return result

    source = _source(
        "quotes",
        "برآورد هزینه",
        [
            report.Field("number", "شمارهٔ تیکت", "text"),
            report.Field("title", "تیکت", "text"),
            report.Field("version", "نسخه", "number"),
            report.Field("status", "وضعیت برآورد", "choice", choices=quotes.STATUS_TITLES),
            report.Field("amount", "مبلغ ریالی", "number", agg=True),
            report.Field("until", "اعتبار تا", "date"),
            report.Field("created_at", "زمان ثبت نسخه", "datetime"),
            report.Field("expiring", "مهلت هفت‌روزه یا گذشته", "bool"),
        ],
        build,
        "created_at",
    )
    return source


def correspondence_source():
    def build(ctx):
        records = []
        for entity in EntityType.objects.filter(
            workspace=ctx.workspace, adapter="", view_settings__internal_correspondence=True, is_active=True
        ).select_related("workspace", "parent"):
            if not permission(entity, ctx.viewer, "view", ctx.request):
                continue
            signed = EntityEvent.objects.filter(
                workspace=ctx.workspace, entity=entity, record_id=OuterRef("pk"), event_type="correspondence.signed"
            )
            rows = (
                record_queryset(entity, ctx.viewer, ctx.request)
                .filter(
                    created_by=ctx.viewer,
                    is_active=True,
                )
                .filter(Exists(signed))
            )
            records.extend(ctx.cap(_date_filter(ctx, rows, "created_at")))
            ctx.cap(records)
        instances = {}
        for row in WorkflowInstance.objects.filter(
            workspace=ctx.workspace, record_id__in=[item.id for item in records]
        ).order_by("-created_at", "-id"):
            instances.setdefault((row.entity_id, row.record_id), row.status)
        return [
            {
                "number": row.number,
                "form": row.entity.title,
                "state": instances.get((row.entity_id, row.id), ""),
                "created_at": row.created_at,
                "_link": f"/entities/{row.entity.code}/{row.id}",
            }
            for row in records
        ]

    return _source(
        "correspondence",
        "مکاتبات ارسالی",
        [
            report.Field("number", "شمارهٔ نامه", "text"),
            report.Field("form", "نوع نامه", "text"),
            report.Field("state", "وضعیت", "choice", choices=dict(WorkflowInstance.Status.choices)),
            report.Field("created_at", "زمان ثبت", "datetime"),
        ],
        build,
        "created_at",
        "created_at",
    )


def saved_source():
    def build(ctx):
        return [
            {
                "name": row.name,
                "source": report.SOURCES[row.source].title,
                "updated_at": row.updated_at,
                "_link": f"/reports/saved/{row.id}",
            }
            for row in ctx.cap(saved_reports.visible(ctx.workspace, ctx.viewer))
            if row.source in report.SOURCES
        ]

    return _source(
        "saved",
        "گزارش‌های ذخیره‌شده",
        [
            report.Field("name", "نام گزارش", "text"),
            report.Field("source", "منبع", "text"),
            report.Field("updated_at", "آخرین تغییر", "datetime"),
        ],
        build,
        "updated_at",
    )


def notifications_source():
    def build(ctx):
        rows = Notification.objects.filter(workspace=ctx.workspace, receiver=ctx.viewer, read_at__isnull=True)
        if not settings.CRM_ASSISTANT_INSIGHTS_ENABLED or not has_permission(
            ctx.viewer, ctx.workspace, "Assistant.Insight.View", request=ctx.request
        ):
            rows = rows.exclude(sender="crm:assistant")
        # Notification bodies and historical business titles can outlive record access.
        return [
            {"created_at": row.created_at, "_link": "/inbox"}
            for row in ctx.cap(_date_filter(ctx, rows, "created_at").order_by("-created_at", "id").only("created_at"))
        ]

    return _source(
        "notifications",
        "اعلان‌های خوانده‌نشده",
        [
            report.Field("created_at", "زمان اعلان", "datetime"),
        ],
        build,
        "created_at",
        "created_at",
    )


def units_source():
    def build(ctx):
        rows = OrganizationUnit.objects.filter(workspace=ctx.workspace, is_active=True)
        if not ctx.scope.all_people:
            rows = rows.filter(Q(id__in=ctx.scope.unit_ids) | Q(manager_id=ctx.viewer.id))
        units = ctx.cap(rows.select_related("manager").order_by("title", "id"))
        titles = {unit.id: unit.title for unit in units}
        return [
            {
                "title": unit.title,
                "parent": titles.get(unit.parent_id),
                "manager": report._person(unit.manager),
                "_link": "/organization",
            }
            for unit in units
        ]

    return _source(
        "org_units",
        "واحدهای سازمانی",
        [
            report.Field("title", "واحد", "text"),
            report.Field("parent", "واحد بالادست", "text"),
            report.Field("manager", "مدیر واحد", "person"),
        ],
        build,
        "title",
    )


def roles_source():
    def build(ctx):
        ids = role_ids(ctx.viewer, ctx.workspace)
        rows = ctx.cap(OrganizationRole.objects.filter(workspace=ctx.workspace, is_active=True, id__in=ids))
        return [{"name": row.name, "created_at": row.created_at} for row in rows]

    return _source(
        "org_roles",
        "نقش‌های حساب",
        [
            report.Field("name", "نقش", "text"),
            report.Field("created_at", "زمان ایجاد نقش", "datetime"),
        ],
        build,
        "name",
    )


def customer_ticket_source():
    def build(ctx):
        issues = ctx.cap(report._tickets(ctx).select_related("workspace"))
        associated = report._related(
            ctx.workspace, ctx.viewer, [issue.id for issue in issues], ("customer", "customers"), ctx.request
        )
        issues = [issue for issue in issues if issue.id in associated]
        deadlines = deadline_states(issues, ctx.workspace, ctx.now)
        return [
            {
                **item,
                "customer": "، ".join(sorted({title for _, title in associated[issue.id]})),
                "category": category_of(issue),
                "late": deadlines.get(issue.id) == "overdue",
                "updated_at": issue.updated_at,
            }
            for item, issue in zip(_ticket_rows(ctx, issues), issues, strict=True)
        ]

    return _source(
        "customer_tickets",
        "تیکت‌های مشتریان",
        [
            report.Field("number", "شماره", "text"),
            report.Field("title", "عنوان کار", "text"),
            report.Field("customer", "مشتری قابل مشاهده", "text"),
            report.Field("category", "دستهٔ وضعیت", "choice", choices=report.CATEGORY_CHOICES),
            report.Field("late", "دیرکرد", "bool"),
            report.Field("updated_at", "آخرین تغییر", "datetime"),
        ],
        build,
        "updated_at",
    )


def feedback_source(intent):
    def build(ctx):
        issues = report._tickets(ctx).filter(portal_account__isnull=False)
        first = EntityEvent.objects.filter(
            workspace=ctx.workspace,
            record_id=OuterRef("pk"),
            event_type="portal.feedback",
        ).order_by("created_at", "id")
        latest = EntityEvent.objects.filter(
            workspace=ctx.workspace,
            record_id=OuterRef("pk"),
            event_type__in=("portal.feedback", "portal.feedback_edited"),
        ).order_by("-created_at", "-id")
        issues = issues.annotate(
            first_feedback=Subquery(first.values("created_at")[:1]),
            rating_record=Subquery(latest.values("metadata__rating")[:1]),
        )
        if intent == "portal.feedback_missing":
            from .ticket_core import open_q

            issues = issues.filter(first_feedback__isnull=True).exclude(open_q()).exclude(portal_stage="rejected")
        else:
            issues = _date_filter(ctx, issues.filter(first_feedback__isnull=False), "first_feedback")
        rows = ctx.cap(issues)
        return [
            {
                **item,
                "rating": issue.rating_record
                if type(issue.rating_record) is int and 1 <= issue.rating_record <= 5
                else None,
                "submitted_at": issue.first_feedback,
            }
            for item, issue in zip(_ticket_rows(ctx, rows), rows, strict=True)
            if intent != "portal.feedback_missing" or can_give_feedback(issue)
        ]

    return _source(
        "feedback",
        "بازخورد درگاه",
        [
            report.Field("number", "شماره", "text"),
            report.Field("title", "کار", "text"),
            report.Field("rating", "امتیاز از ۵", "number", agg=True),
            report.Field("submitted_at", "نخستین ثبت بازخورد", "datetime"),
        ],
        build,
        "submitted_at",
        "first_feedback",
    )


def reopened_source():
    def build(ctx):
        visible = report.ticket_rows(ctx.viewer, ctx.workspace, ctx.scope, ctx.request)
        events = ctx.cap(
            _date_filter(
                ctx,
                EntityEvent.objects.filter(
                    workspace=ctx.workspace,
                    record_id__in=visible.values("id"),
                    event_type="ticket.reopened",
                ),
                "created_at",
            )
            .order_by("-created_at", "-id")
            .only("record_id", "created_at")
        )
        issues = visible.in_bulk({item.record_id for item in events})
        rows = [event for event in events if event.record_id in issues]
        tickets = _ticket_rows(ctx, [issues[event.record_id] for event in rows])
        return [{**item, "created_at": event.created_at} for item, event in zip(tickets, rows, strict=True)]

    return _source(
        "reopened",
        "بازگشایی‌ها",
        [
            report.Field("number", "شماره", "text"),
            report.Field("title", "تیکت", "text"),
            report.Field("created_at", "زمان بازگشایی", "datetime"),
        ],
        build,
        "created_at",
        "created_at",
    )


def delay_source(ticket, match):
    def build(ctx):
        issues = match(ctx, report._tickets(ctx), ticket)
        issue = issues[0]
        detail = (
            WorkflowDelayReport.objects.filter(
                issue=issue, target_at=issue.target_at, target_at__isnull=False, step_run__isnull=True
            )
            .order_by("-created_at", "-id")
            .first()
        )
        if detail is None:
            return []
        return [
            {
                **_ticket_rows(ctx, issues)[0],
                "reason": detail.reason,
                "target": detail.target_at,
                "expected": detail.expected_at,
                "created_at": detail.created_at,
            }
        ]

    return _source(
        "delay_detail",
        "گزارش تأخیر",
        [
            report.Field("number", "شماره", "text"),
            report.Field("title", "تیکت", "text"),
            report.Field("reason", "علت اعلامی ثبت‌کننده", "text"),
            report.Field("target", "موعد گزارش‌شده", "datetime"),
            report.Field("expected", "زمان پایان اعلام‌شده", "datetime"),
            report.Field("created_at", "زمان ثبت", "datetime"),
        ],
        build,
        "created_at",
    )
