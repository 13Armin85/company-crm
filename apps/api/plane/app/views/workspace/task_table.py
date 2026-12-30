"""One page of the task tables ("همه کارها" and "کارهای من"), filtered on the server.

Project work items and standalone workspace tasks share the Issue table, so a
single ordered queryset serves both and paging needs no merging. The rules
mirror the browser code they replace (filter-rules.ts and task-access.ts).
"""

import re
import json
from datetime import timedelta
from uuid import UUID

from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError

from plane.app.permissions.crm import require_permission
from plane.app.services.access_control import has_permission
from plane.app.services.table_filters import UNASSIGNED, WORKSPACE_TASKS, deadline_q, parse_day, status_q
from plane.app.services.table_page import count_by_filters, list_values, normalize, paginate
from plane.app.services.task_policy import is_workspace_administrator
from plane.app.services.task_visibility import visible_issues, personal_issue_q, current_assignee_q
from plane.app.views.base import BaseAPIView
from plane.app.services.work_table_serialization import serialize_work_rows
from plane.app.services.work_groups import filter_work_group, filter_ticket_types
from plane.app.services.work_table_query import unique_work_rows
from plane.middleware.performance import performance_call, performance_stage
from plane.db.models import Issue, IssueActivity, IssueAssignee, Notification, Workspace, TicketRoutingDecision

STANDALONE_STATUS = {
    "Todo": "todo",
    "In Progress": "in_progress",
    "Review": "review",
    "Done": "done",
    "Blocked": "blocked",
}
PRIORITIES = {"urgent", "high", "medium", "low", "none"}
from plane.utils.work_statuses import STATUS_CATEGORIES, WORK_STATUSES

DONE = Q(project__isnull=False, state__group__in=("completed", "cancelled")) | Q(
    project__isnull=True, status__in=[code for code, category in STATUS_CATEGORIES.items() if category == "done"]
)
ARCHIVED = Q(archived_at__isnull=False) | Q(project__archived_at__isnull=False)


def _identifier_values(request, param, sentinel):
    values = list_values(request, param)
    if len(values) > 100:
        raise ValidationError({param: "حداکثر ۱۰۰ مورد انتخاب کنید."})
    try:
        return [str(UUID(value)) if value != sentinel else value for value in values]
    except (ValueError, AttributeError):
        raise ValidationError({param: "شناسهٔ انتخاب‌شده معتبر نیست."})


def _statuses(values):
    standalone = [
        STANDALONE_STATUS.get(value, value)
        for value in values
        if value in STANDALONE_STATUS or value in STATUS_CATEGORIES
    ]
    return Q(project__isnull=False) & status_q(values) | Q(project__isnull=True, status__in=standalone)


def _search(raw):
    query = Q()
    text = raw.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    for term in normalize(text).split():
        reference = re.fullmatch(r"([a-z0-9]+)-([0-9]{1,10})", term)
        forms = {term, term.replace("ی", "ي").replace("ک", "ك")}
        any_field = Q()
        for form in forms:
            any_field |= (
                Q(name__icontains=form)
                | Q(project__name__icontains=form)
                | Q(project__identifier__icontains=form)
                | Q(assignee__display_name__icontains=form)
                | Q(created_by__display_name__icontains=form)
                | Q(issue_assignee__assignee__display_name__icontains=form, issue_assignee__deleted_at__isnull=True)
                | Q(labels__name__icontains=form)
            )
        if term.isdigit() and int(term) <= 2147483647:
            any_field |= Q(sequence_id=int(term))
        if reference and int(reference[2]) <= 2147483647:
            sequence = int(reference[2])
            prefix = reference[1].upper()
            any_field |= Q(project__identifier__iexact=prefix, sequence_id=sequence)
            if prefix == "TEAM":
                any_field |= Q(project__isnull=True, sequence_id=sequence)
        query &= any_field
    return query


class TaskTableEndpoint(BaseAPIView):
    read_only_post = True

    def initial(self, request, *args, **kwargs):
        with performance_stage(request, "authentication"):
            return super().initial(request, *args, **kwargs)

    def post(self, request, slug):
        # Body transport keeps Persian column titles and large filter selections out
        # of URL/request-line limits; the exact same read/visibility path handles it.
        from django.http import QueryDict

        data = request.data
        if (
            not isinstance(data, dict)
            or data.get("export") != "csv"
            or len(data) > 40
            or any(not isinstance(value, str) for value in data.values())
            or sum(len(value) for value in data.values()) > 512000
        ):
            raise ValidationError("درخواست خروجی CSV معتبر نیست.")
        params = QueryDict("", mutable=True)
        params.update(data)
        request._request.GET = params
        return self.get(request, slug=slug)

    @require_permission("Issue.View")
    def get(self, request, slug):
        return self.query_table(request, slug)

    @staticmethod
    def query_table(request, slug, *, personal_filter=None, record_id=None):
        exporting = request.query_params.get("export") == "csv"
        if exporting and not has_permission(request.user, slug, "Export.Data", request=request):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("مجوز دریافت خروجی اطلاعات را ندارید.")
        counts_only = request.query_params.get("counts_only") == "true"
        include_counts = counts_only or request.query_params.get("include_counts", "true") not in {"false", "0"}
        if exporting:
            counts_only, include_counts = False, False
        user = request.user
        from plane.app.services.work_table_columns import (
            apply_filters,
            parse_filters,
            column_options,
            closed_work_q,
            ensure_column_access,
        )

        flat_tabs = request.query_params.get("tabs") == "unified"
        column_filters = parse_filters(request)
        options_for = request.query_params.get("options_for")
        performance_call(
            request,
            "permission",
            ensure_column_access,
            user,
            slug,
            set(column_filters) | ({options_for} if options_for else set()),
        )
        project_ids = _identifier_values(request, "project_ids", WORKSPACE_TASKS)
        assignee_ids = _identifier_values(request, "assignee_ids", UNASSIGNED)
        search = request.query_params.get("q", "").strip()
        if len(search) > 300 or len(search.split()) > 20:
            raise ValidationError({"q": "جست‌وجو حداکثر ۳۰۰ نویسه و ۲۰ واژه باشد."})
        admin = is_workspace_administrator(user, slug) or has_permission(
            user, slug, "Role.Permission.Assign", request=request
        )
        can_view_all = any(
            has_permission(user, slug, code, request=request)
            for code in ("Issue.ViewAll", "Issue.ViewUnprojected", "Issue.ViewManagedProjects")
        )
        view = request.query_params.get("view", "all") if can_view_all else "mine"
        sent_ids = TicketRoutingDecision.objects.filter(
            issue__workspace__slug=slug, outcome="referred", referred_by=user
        ).values("issue_id")
        all_referred_ids = TicketRoutingDecision.objects.filter(issue__workspace__slug=slug, outcome="referred").values(
            "issue_id"
        )
        assigned_to_me = IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee=user)
        referred_by_me = Q(pk__in=sent_ids) & ~Q(Exists(assigned_to_me)) & ~Q(assignee=user)
        was_assigned = (
            Exists(IssueAssignee.all_objects.filter(workspace__slug=slug, issue_id=OuterRef("pk"), assignee=user))
            | Exists(
                IssueActivity.all_objects.filter(
                    workspace__slug=slug, issue_id=OuterRef("pk"), field="assignees"
                ).filter(Q(old_identifier=user.id) | Q(new_identifier=user.id))
            )
            | Exists(
                Notification.all_objects.filter(
                    workspace__slug=slug,
                    receiver=user,
                    entity_name="workspace_task",
                    sender="crm:workspace_task",
                    entity_identifier=OuterRef("pk"),
                    data__issue_activity__field="assignees",
                ).filter(
                    Q(data__issue_activity__new_identifier=str(user.id))
                    | Q(data__issue_activity__old_identifier=str(user.id))
                )
            )
        )
        assigned = Q(Exists(assigned_to_me))
        rows = performance_call(
            request,
            "visibility",
            visible_issues,
            Issue.objects.filter(workspace__slug=slug, is_draft=False, project__deleted_at__isnull=True),
            user,
            slug,
            request=request,
            personal_only=flat_tabs and view == "mine",
        )
        rows = performance_call(
            request, "filtering", filter_work_group, rows, request.query_params.get("work_group"), slug
        )
        rows = performance_call(
            request, "filtering", filter_ticket_types, rows, list_values(request, "ticket_types"), slug
        )
        raw_drilldown = request.query_params.get("dashboard_filter")
        dashboard_view = request.query_params.get("dashboard_view")
        if raw_drilldown or dashboard_view:
            if len(raw_drilldown or "") > 20000 or len(dashboard_view or "") > 100:
                raise ValidationError("فیلتر نمودار بیش از حد بزرگ است.")
            try:
                drilldown = json.loads(raw_drilldown) if raw_drilldown else None
            except (TypeError, ValueError, RecursionError):
                raise ValidationError("فیلتر نمودار معتبر نیست.")
            if raw_drilldown and not isinstance(drilldown, dict):
                raise ValidationError("فیلتر نمودار معتبر نیست.")
            # Use exactly the chart's scoped source and condition validator. Apply
            # the subquery before counts, pagination, options and CSV projection.
            from plane.app.services.dashboard_widgets import ticket_drilldown_ids

            workspace = Workspace.objects.get(slug=slug)
            rows = rows.filter(pk__in=ticket_drilldown_ids(request, workspace, drilldown, dashboard_view))
        if not flat_tabs:
            rows = rows.exclude(state__group="triage")
        today = parse_day(request.query_params.get("today")) or timezone.localdate()
        received = assigned & ~Q(created_by=user) & ~DONE & ~ARCHIVED
        in_progress = Q(project__isnull=True, status="in_progress") | Q(
            project__isnull=False, state__semantic_code="in_progress"
        )
        if flat_tabs:
            rows = rows.exclude(ARCHIVED)
            closed = closed_work_q()
            tab_filters = {
                "all": Q(),
                "in_progress": in_progress,
                "referred": Q(pk__in=all_referred_ids),
                "unreferred": (
                    current_assignee_q([user.id]) if view == "mine" else ~Q(pk__in=all_referred_ids)
                ),
                "active": ~closed,
                "overdue": ~closed
                & (
                    in_progress & Q(target_anchor_at__isnull=False, target_at__lt=timezone.now())
                    | Q(target_minutes__isnull=True, target_date__lt=today)
                ),
                "closed": closed,
                "portal": Q(portal_account__isnull=False)
                | Q(portal_stage="awaiting_customer")
                | Q(state__semantic_code="awaiting_customer")
                | Q(state__group="triage"),
                "unassigned": Q(assignee__isnull=True)
                & ~Q(Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk")))),
            }
            counts, extra = {}, {}
        elif view == "mine":
            from plane.app.services.ticket_core import overdue_q

            # A sent task remains in the sender's own work alongside the recipient's.
            personal = personal_issue_q(user, slug)
            mine = personal & (assigned | Q(assignee=user) | Q(created_by=user)) & ~ARCHIVED
            open_rows = mine & ~DONE
            tab_filters = {
                "in_progress": personal & in_progress & ~ARCHIVED,
                "all": open_rows,
                "history": personal,
                "mine": personal & assigned & ~DONE & ~ARCHIVED,
                "overdue": personal & overdue_q() & ~ARCHIVED,
                "done": personal & DONE,
                "referred": referred_by_me & ~ARCHIVED,
                "today": open_rows & Q(target_date__isnull=False, target_date__lte=today),
                "upcoming": open_rows & (Q(target_date__isnull=True) | Q(target_date__gt=today)),
            }
            counts = (
                performance_call(
                    request,
                    "counts",
                    count_by_filters,
                    rows,
                    {
                        **tab_filters,
                        "completed_week": mine & Q(completed_at__gte=timezone.now() - timedelta(days=7)),
                    },
                )
                if include_counts
                else {}
            )
            extra = {"stats": {"completed_this_week": counts.pop("completed_week")}} if include_counts else {}
        else:
            rows = rows.exclude(ARCHIVED)
            tab_filters = (
                {"in_progress": in_progress, "all": Q(), "referred": Q(pk__in=all_referred_ids)}
                if admin
                else {
                    "in_progress": in_progress,
                    "all": Q(),
                    "received": received,
                    "history": Q(was_assigned) | assigned,
                    "sent": (Q(created_by=user) & ~assigned),
                }
            )
            extra = {}
            counts = performance_call(request, "counts", count_by_filters, rows, tab_filters) if include_counts else {}
        extra["tab_counts"] = counts
        tab = request.query_params.get("tab", "")
        if flat_tabs and tab == "waiting_customer":
            tab = "portal"
        selected_tab = tab_filters.get(tab, tab_filters["all"])
        if not flat_tabs:
            rows = rows.filter(selected_tab)

        statuses = list_values(request, "statuses")
        if statuses:
            rows = rows.filter(_statuses(statuses))
        priorities = [value.lower() for value in list_values(request, "priorities") if value.lower() in PRIORITIES]
        if priorities:
            rows = rows.filter(priority__in=priorities)
        if project_ids:
            rows = rows.filter(
                Q(project_id__in=[value for value in project_ids if value != WORKSPACE_TASKS])
                | (Q(project__isnull=True) if WORKSPACE_TASKS in project_ids else Q(pk__in=[]))
            )
        if assignee_ids:
            named = [value for value in assignee_ids if value != UNASSIGNED]
            query = Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee_id__in=named))
            if UNASSIGNED in assignee_ids:
                query = query | ~Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk")))
            rows = rows.filter(query)
        rows = rows.filter(deadline_q(request, "target_date", completed=DONE))
        if search:
            from plane.app.services.work_table_columns import phone_tickets, ticket_date_search

            query = _search(search)
            selected = ticket_date_search(search)
            if selected:
                dates = phone_tickets(slug).filter(data__ticket_call_date=selected)
                query |= Q(pk__in=dates.values("source_id"))
            rows = rows.filter(pk__in=rows.filter(query).values("pk"))
        rows = performance_call(
            request,
            "filtering",
            apply_filters,
            rows,
            column_filters,
            exclude=options_for,
            request=request,
            workspace=slug,
        )
        rows = unique_work_rows(rows)
        if flat_tabs:
            if include_counts and not options_for:
                extra["tab_counts"] = performance_call(request, "counts", count_by_filters, rows, tab_filters)
            rows = rows.filter(selected_tab)
        if record_id is not None:
            rows = rows.filter(pk=record_id)
        if personal_filter is not None:
            category, start, end, specific_day = personal_filter
            if category == "today":
                rows = rows.filter(target_date=today).exclude(closed)
            elif category == "completed":
                completed = Q(project__isnull=False, state__group="completed") | Q(
                    project__isnull=True, status__in=[code for code, _, group in WORK_STATUSES if group == "completed"]
                )
                rows = rows.filter(completed, completed_at__gte=start, completed_at__lt=end)
            elif category == "sent":
                rows = rows.filter(referred_by_me)
                if specific_day:
                    rows = rows.filter(pk__in=sent_ids.filter(created_at__gte=start, created_at__lt=end))
            elif specific_day and category in {"all", "active"}:
                rows = rows.filter(Q(target_date=today) | Q(start_date=today))
        if options_for:
            return Response(
                column_options(rows, options_for, request, workspace=slug),
                headers={"Cache-Control": "private, no-store"},
            )
        # Ticket 5 ready filters (من / بدون مسئول / عقب‌افتاده / بسته‌شده) on top of the same visibility,
        # tab and filters; counts are computed on the server before the preset narrows the rows.
        from plane.app.services.ticket_core import preset_counts, preset_filter

        if include_counts and not flat_tabs:
            extra["preset_counts"] = performance_call(request, "counts", preset_counts, rows, user)
        if counts_only:
            return Response(
                {"results": [], "count": 0, "page": 1, "pages": 1, "page_size": 10, **extra, "is_admin": admin},
                headers={"Cache-Control": "private, no-store"},
            )
        preset = request.query_params.get("preset", "")
        if preset and preset != "all":
            rows = preset_filter(rows, preset, user)
        rows = rows.order_by("-created_at", "id")

        project_states = {}

        def serialize(chunk):
            with performance_stage(request, "pagination"):
                # DISTINCT must not evaluate three correlated history predicates
                # for every matching ticket before LIMIT. Project those flags
                # only while hydrating the already-authorized page below.
                chunk = list(chunk.only("id"))
            return performance_call(
                request,
                "serialization",
                serialize_work_rows,
                chunk,
                user,
                slug,
                project_states,
                assignment_history=was_assigned,
                request=request,
            )

        if exporting:
            from plane.app.services.work_table_export import work_table_csv

            return work_table_csv(request, slug, rows, serialize)
        response = paginate(request, rows, serialize, extra={**extra, "is_admin": admin})
        response.data["project_states"] = project_states
        response._native_mask_targets = {"issues/": [], "projects/": []}
        for result in response.data["results"]:
            item = result["item"]
            response._native_mask_targets["issues/"].append(item)
            for field in ("project_detail", "project_context"):
                if isinstance(item.get(field), dict) and item[field].get("id"):
                    response._native_mask_targets["projects/"].append(item[field])
        response["Cache-Control"] = "private, no-store"
        return response
