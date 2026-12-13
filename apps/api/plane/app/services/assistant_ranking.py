"""Rank explicitly selected groups using authorized ticket data and recorded attribution."""

from collections import Counter

from django.db.models import OuterRef, Q, Subquery

from plane.db.models import EntityEvent, IssueAssignee, User
from plane.utils.work_statuses import WORK_STATUSES

from . import report_sources as reports
from .report_scope import ticket_rows
from .ticket_core import category_of, deadline_states, open_q


MEASURE_LABELS = {
    "completed": "کارهای انجام‌شده",
    "closed": "کارهای پایان‌یافته",
    "created": "کارهای ثبت‌شده",
    "overdue": "کارهای عقب‌افتاده",
    "in_progress": "کارهای در حال انجام",
    "open": "کارهای باز",
    "total": "کارها",
}
DIMENSION_LABELS = {
    "person": "افراد",
    "project": "پروژه‌ها",
    "priority": "اولویت‌ها",
    "category": "وضعیت‌ها",
    "issue_type": "انواع تیکت",
}
COMPLETED_STATUSES = {code for code, _, group in WORK_STATUSES if group == "completed"}


def title(spec):
    return f"رتبه‌بندی {DIMENSION_LABELS[spec.dimension]} بر اساس تعداد {MEASURE_LABELS[spec.measure]}"


def _tickets(ctx, spec, project_id):
    rows = ticket_rows(ctx.viewer, ctx.workspace, ctx.scope, ctx.request)
    if project_id:
        rows = rows.filter(project_id=project_id)
    if spec.priority:
        if spec.priority.startswith("!"):
            rows = rows.exclude(priority=spec.priority[1:])
        else:
            rows = rows.filter(priority=spec.priority)
    event_time = "completed_at" if spec.measure in {"closed", "completed"} else "created_at"
    if event_time == "completed_at":
        rows = rows.filter(completed_at__isnull=False)
        if spec.measure == "completed":
            rows = rows.filter(
                Q(project__isnull=True, status__in=COMPLETED_STATUSES)
                | Q(project__isnull=False, state__group="completed")
            )
    elif spec.measure == "open":
        rows = rows.filter(open_q())
    if ctx.date_from:
        start, end = ctx.moment_range()
        rows = rows.filter(**{f"{event_time}__gte": start, f"{event_time}__lt": end})
    if spec.dimension == "person" and event_time == "completed_at":
        # A reassignment after closure does not change who recorded the completion.
        completed_by = EntityEvent.objects.filter(
            workspace=ctx.workspace, entity__code="ticket", record_id=OuterRef("pk"),
            event_type="ticket.category_changed", metadata__category_after="done",
            created_at__gte=OuterRef("completed_at"),
        ).order_by("created_at", "id").values("created_by_id")[:1]
        rows = rows.annotate(rank_actor=Subquery(completed_by))
    tickets = ctx.cap(
        rows.select_related("state", "type")
        .defer("description_html", "description_stripped", "description_binary")
        .order_by("id")
    )
    if spec.measure == "in_progress":
        return [ticket for ticket in tickets if category_of(ticket) == "in_progress"]
    if spec.measure == "overdue":
        states = deadline_states(tickets, ctx.workspace, ctx.now)
        return [ticket for ticket in tickets if states.get(ticket.pk) == "overdue"]
    return tickets


def _people_counts(ctx, spec, tickets):
    people = ctx.requested_people("person")
    if people is None:
        people = ctx.scope.user_ids
    assignments = {}
    if spec.measure not in {"closed", "completed", "created"}:
        for ticket_id, person_id in IssueAssignee.objects.filter(
            issue_id__in=[ticket.pk for ticket in tickets], assignee_id__in=people,
        ).values_list("issue_id", "assignee_id"):
            assignments.setdefault(ticket_id, set()).add(person_id)
    counts = Counter()
    for ticket in tickets:
        if spec.measure in {"completed", "closed"}:
            ids = {ticket.rank_actor}
        elif spec.measure == "created":
            ids = {ticket.created_by_id}
        else:
            ids = assignments.get(ticket.pk, set())
        counts.update(ids & people)
    return {user.pk: (reports._person(user), counts[user.pk]) for user in User.objects.filter(pk__in=counts)}


def _group_counts(ctx, spec, tickets):
    if spec.dimension == "project":
        from .assistant_adapters import projects_for

        candidates = projects_for(ctx.workspace, ctx.viewer, ctx.request)
        titles = dict(candidates.filter(pk__in={ticket.project_id for ticket in tickets}).values_list("pk", "name"))
        counts = Counter(ticket.project_id for ticket in tickets if ticket.project_id is None or ticket.project_id in titles)
        return {key: (titles.get(key, "بدون پروژه"), count) for key, count in counts.items()}
    if spec.dimension == "priority":
        counts = Counter(ticket.priority for ticket in tickets)
        return {key: (reports.PRIORITY_CHOICES.get(key, "بدون اولویت"), count) for key, count in counts.items()}
    if spec.dimension == "category":
        counts = Counter(category_of(ticket) for ticket in tickets)
        return {key: (reports.CATEGORY_CHOICES[key], count) for key, count in counts.items()}
    counts = Counter((ticket.type_id, ticket.type.name if ticket.type_id else "بدون نوع") for ticket in tickets)
    return {key: (key[1], count) for key, count in counts.items()}


def _name(value):
    return value["name"] if isinstance(value, dict) else value


def method(spec):
    if spec.dimension != "person":
        return "شمارش تیکت‌های منطبق با شرط‌ها در هر گروه."
    if spec.measure in {"completed", "closed"}:
        return "هر کار به نام کاربری شمرده می‌شود که تغییر به وضعیت پایانی را ثبت کرده است. کارهای بدون ثبت معتبرِ تغییر وضعیت در رتبه‌بندی افراد نمی‌آیند."
    if spec.measure == "created":
        return "هر کار به نام ثبت‌کنندهٔ آن شمرده می‌شود."
    return "هر کار یک بار برای هر گیرندهٔ فعلی آن شمرده می‌شود."


def source(spec, project_id):
    dimension = "person" if spec.dimension == "person" else "label"
    count_method = method(spec)

    def build(ctx):
        issues = _tickets(ctx, spec, project_id)
        grouped = _people_counts(ctx, spec, issues) if dimension == "person" else _group_counts(ctx, spec, issues)
        direction = -1 if spec.order == "desc" else 1
        ordered = sorted(
            grouped.items(),
            key=lambda item: (direction * item[1][1], _name(item[1][0]).casefold(), str(item[0])),
        )
        return [
            {"rank": rank, dimension: label, "count": count}
            for rank, (_, (label, count)) in enumerate(ordered[:spec.limit or None], 1)
        ]

    fields = [
        reports.Field("rank", "رتبه", "number", filter=False),
        reports.Field(dimension, "فرد" if dimension == "person" else "عنوان", "person" if dimension == "person" else "text"),
        reports.Field("count", f"تعداد {MEASURE_LABELS[spec.measure]}", "number", agg=True, method=count_method),
    ]
    return reports.Source(
        code="assistant_ticket_ranking", title=title(spec), description=count_method, fields=fields,
        default={"columns": [field.key for field in fields], "sort": [{"field": "rank", "dir": "asc"}]},
        build=build, date_field="completed_at" if spec.measure in {"completed", "closed"} else "created_at",
        date_label="زمان پایان" if spec.measure in {"completed", "closed"} else "زمان ثبت",
    )
