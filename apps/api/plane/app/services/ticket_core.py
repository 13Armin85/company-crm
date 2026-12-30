"""Ticket 5 — ticket core on the native ``Issue`` row.

Single sources of truth:
- status category: :func:`work_category` / :func:`category_expression` (ن۶);
- deadline: ``Issue.target_*`` columns (decision 1), computed only through
  ``work_calendar.add_available_time`` / ``available_minutes_between``;
- history: ``EntityEvent`` rows on the ticket's public record id (append-only),
  plus ``TicketRoutingDecision`` for the referral chain and ``WorkflowExtension``
  / ``WorkflowDelayReport`` (ticket-level rows, ``issue`` set, ``step_run`` NULL).

Nothing here touches attendance, presence, overtime or payroll data.
"""

from datetime import datetime, time, timedelta

from django.db import transaction
from django.db.models import Case, CharField, Exists, OuterRef, Q, Value, When
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from plane.db.models import (
    EntityEvent,
    EntityType,
    Issue,
    IssueAssignee,
    IssueType,
    State,
    TicketRoleQueueEntry,
    TicketRoutingDecision,
    User,
    WorkflowDefinition,
    WorkflowDelayReport,
    WorkflowExtension,
    WorkflowInstance,
    WorkspaceMember,
)
from .access_control import has_permission
from .work_calendar import add_available_time, available_minutes_between, calendar_zone, schedule_for


def lock_ticket(workspace_id, issue_id):
    """Fail fast before taking overlapping row locks; unrelated tickets stay concurrent."""
    from django.db import connection
    from .workflow_engine import Conflict

    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", [f"crm-ticket-write:{workspace_id}:{issue_id}"]
        )
        if not cursor.fetchone()[0]:
            raise Conflict("این تیکت هم‌زمان در حال تغییر است؛ پس از دریافت نسخهٔ جدید دوباره تلاش کنید.")


def sync_ticket_revision(issue):
    from plane.db.models import EntityRecord

    EntityRecord.all_objects.filter(
        workspace_id=issue.workspace_id, source_id=issue.pk, entity__adapter__in=["ticket", "task"]
    ).exclude(revision=issue.revision).update(revision=issue.revision)


@transaction.atomic
def advance_ticket_revision(issue):
    """Related-table or explicit business changes share the native ticket revision."""
    from django.db.models import F

    lock_ticket(issue.workspace_id, issue.pk)
    Issue.all_objects.filter(pk=issue.pk).update(revision=F("revision") + 1)
    issue.revision = Issue.all_objects.values_list("revision", flat=True).get(pk=issue.pk)
    issue._revision_before = issue.revision - 1
    sync_ticket_revision(issue)


def check_ticket_revision(issue, data):
    """Legacy clients may omit a revision; supplied revisions are always enforced."""
    revision = data.get("revision")
    if revision is not None and (
        isinstance(revision, bool) or not isinstance(revision, int) or revision != issue.revision
    ):
        from .workflow_engine import Conflict

        raise Conflict("نسخهٔ تیکت تغییر کرده است؛ تغییرات خود را با نسخهٔ جدید ادغام کنید.")


TODO, IN_PROGRESS, DONE = "todo", "in_progress", "done"
CATEGORY_TITLES = {TODO: "انجام‌نشده", IN_PROGRESS: "در حال انجام", DONE: "انجام‌شده", "unknown": "وضعیت سفارشی"}
# Plane state groups → category. cancelled is "done" (decision 8): it closes the ticket.
GROUP_CATEGORY = {
    "backlog": TODO,
    "unstarted": TODO,
    "triage": TODO,
    "started": IN_PROGRESS,
    "completed": DONE,
    "cancelled": DONE,
}
# task-status codes (tickets without a project) → category; review/blocked are still in progress.
from plane.utils.work_statuses import STATUS_CATEGORIES

STATUS_CATEGORY = STATUS_CATEGORIES
CLOCK_STOP_STATUSES = frozenset(code for code, category in STATUS_CATEGORY.items() if category == DONE)
NEAR_DUE_PERCENT = 20  # decision 9
CALENDAR_LABELS = {
    "person": "برنامهٔ فرد",
    "exception": "استثنای برنامهٔ فرد",
    "team": "برنامهٔ تیم",
    "company": "برنامهٔ شرکت",
}
CALENDAR_HELP = {
    "person": "برنامهٔ کاری شخصی مسئول برای روز شروع ثبت شده است.",
    "exception": "برای روز شروع، استثنای برنامهٔ کاری مسئول (مثلاً تعطیلی یا شیفت) اعمال شده است.",
    "team": "مسئول برنامهٔ شخصی ندارد؛ برنامهٔ واحد/تیم او به کار رفته است.",
    "company": "نه برنامهٔ شخصی و نه برنامهٔ تیم وجود دارد؛ برنامهٔ عمومی شرکت به کار رفته است.",
}


# ---------------------------------------------------------------- ن۶ status categories


def work_category(*, group=None, status=None, project=True):
    """A broad category never invents a precise status for a custom value."""
    if project:
        return GROUP_CATEGORY.get(str(group or "").lower(), "unknown")
    return STATUS_CATEGORY.get(str(status or "").lower(), "unknown")


def category_of(issue):
    if issue.project_id:
        group = issue.state.group if issue.state_id else None
        return work_category(group=group)
    return work_category(status=issue.status, project=False)


def clock_finished(issue):
    """All existing completed/cancelled statuses stop the clock."""
    return category_of(issue) == DONE


def clock_running(issue):
    """Only the explicit in-progress status consumes the ticket's time budget."""
    if issue.project_id:
        return bool(issue.state_id and issue.state.semantic_code == IN_PROGRESS)
    return issue.status == IN_PROGRESS


def clock_open_q():
    return Q(project__isnull=True, status=IN_PROGRESS) | Q(project__isnull=False, state__semantic_code=IN_PROGRESS)


def category_expression():
    """SQL twin of :func:`category_of` for filters, counters and kanban grouping."""
    whens = [
        When(project__isnull=True, status__in=[k for k, v in STATUS_CATEGORY.items() if v == cat], then=Value(cat))
        for cat in (IN_PROGRESS, DONE)
    ] + [
        When(
            project__isnull=False, state__group__in=[k for k, v in GROUP_CATEGORY.items() if v == cat], then=Value(cat)
        )
        for cat in (IN_PROGRESS, DONE)
    ]
    whens.extend(
        [
            When(
                project__isnull=True,
                status__in=[key for key, value in STATUS_CATEGORY.items() if value == TODO],
                then=Value(TODO),
            ),
            When(
                project__isnull=False,
                state__group__in=[key for key, value in GROUP_CATEGORY.items() if value == TODO],
                then=Value(TODO),
            ),
        ]
    )
    return Case(*whens, default=Value("unknown"), output_field=CharField())


def open_q(prefix=""):
    """Q for tickets not in the "done" category."""
    done_groups = [k for k, v in GROUP_CATEGORY.items() if v == DONE]
    done_status = [k for k, v in STATUS_CATEGORY.items() if v == DONE]
    return ~(
        Q(**{f"{prefix}project__isnull": True, f"{prefix}status__in": done_status})
        | Q(**{f"{prefix}project__isnull": False, f"{prefix}state__group__in": done_groups})
    )


def overdue_q(now=None):
    now = now or timezone.now()
    return open_q() & Q(
        target_minutes__isnull=True, target_date__lt=now.astimezone(calendar_zone(None)).date()
    ) | clock_open_q() & Q(target_anchor_at__isnull=False, target_at__isnull=False, target_at__lt=now)


def unassigned_q():
    active = IssueAssignee.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True)
    queued = TicketRoleQueueEntry.objects.filter(issue_id=OuterRef("pk"), status="open", deleted_at__isnull=True)
    return ~Q(Exists(active)) | Q(Exists(queued))


def preset_q(preset, user, now=None):
    """Shared predicates for the ready filters and their counters."""
    if preset in (None, "", "all"):
        return Q()
    if preset == "mine":
        return Q(Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee=user)))
    if preset == "unassigned":
        return unassigned_q()
    if preset == "overdue":
        return overdue_q(now)
    if preset == "closed":
        return ~open_q()
    if preset == "portal":
        # Ticket 7: the portal triage queue is a filter on the same work list, not a separate page.
        return Q(portal_account__isnull=False, portal_stage__in=("pending", "awaiting_customer"))
    raise ValidationError({"preset": "فیلتر آماده معتبر نیست."})


def preset_filter(queryset, preset, user, now=None):
    """Ready filters of ن۷; applied after visibility, never instead of it."""
    return queryset.filter(preset_q(preset, user, now)).distinct()


PRESETS = ("all", "mine", "unassigned", "overdue", "closed", "portal")


def preset_counts(queryset, user, now=None):
    from .table_page import count_by_filters

    now = now or timezone.now()
    return count_by_filters(queryset, {name: preset_q(name, user, now) for name in PRESETS})


# ---------------------------------------------------------------- helpers


def root_entity(workspace_id):
    return EntityType.objects.filter(workspace_id=workspace_id, code="ticket", parent__isnull=True).first()


def fa_moment(value, workspace):
    from .workflow_engine import fa_moment as engine_moment

    return engine_moment(value, workspace)


def iso(value, workspace):
    return value.astimezone(calendar_zone(workspace)).isoformat() if value else None


def user_name(user):
    return (user.display_name or user.email or user.username) if user else ""


def _reason(data, key="reason", required=True):
    value = data.get(key)
    value = value.strip() if isinstance(value, str) else ""
    if required and not value:
        raise ValidationError({key: "ثبت دلیل الزامی است."})
    if len(value) > 2000:
        raise ValidationError({key: "متن حداکثر می‌تواند ۲۰۰۰ نویسه باشد."})
    return value


def _moment(value, label, workspace):
    if not isinstance(value, str) or not value:
        raise ValidationError({label: "زمان را انتخاب کنید."})
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValidationError({label: "قالب زمان معتبر نیست."})
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=calendar_zone(workspace))


def ensure_minutes(value, label="minutes", allow_empty=False):
    if value in (None, "") and allow_empty:
        return None
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        raise ValidationError({label: "مدت را به دقیقهٔ کاری وارد کنید."})
    if minutes <= 0 or minutes > 60 * 24 * 365:
        raise ValidationError({label: "مدت باید بیشتر از صفر و کمتر از یک سال کاری باشد."})
    return minutes


def record(issue, actor, event_type, *, field="", before=None, after=None, reason="", **metadata):
    """Append one history row on the ticket (never updated or deleted)."""
    from .entity_records import json_value

    from .ticket_batch_context import ticket_write_metadata

    context = ticket_write_metadata.get() or {"source": "system"}
    metadata = {
        **context,
        "actor_type": "user" if context.get("actor_id", getattr(actor, "id", actor)) else "system",
        "correlation_id": context.get("request_id") or context.get("job_run_id") or str(issue.pk),
        "project_id": str(issue.project_id) if issue.project_id else None,
        "revision_before": getattr(issue, "_revision_before", issue.revision),
        "revision_after": issue.revision,
        **metadata,
    }
    if "actor_id" in context:
        actor = context["actor_id"]
    event = EntityEvent(
        workspace_id=issue.workspace_id,
        entity=root_entity(issue.workspace_id),
        record_id=issue.id,
        event_type=event_type,
        field=field,
        before=json_value(before),
        after=json_value(after),
        metadata={**{k: json_value(v) for k, v in metadata.items()}, **({"reason": reason} if reason else {})},
        created_by_id=getattr(actor, "id", actor),
    )
    event.save(created_by_id=getattr(actor, "id", actor))
    return event


def _notify(issue, receivers, actor_id, title, message, kind, extension_id=None):
    from .crm_notifications import notify_members

    from functools import partial

    publish = partial(
        notify_members,
        issue.workspace_id,
        [r for r in receivers if r],
        actor_id=actor_id,
        sender=f"crm:ticket:{kind}",
        project_id=issue.project_id,
        entity_name="issue",
        entity_id=issue.id,
        title=title,
        message=message,
        data={
            "crm_event": {
                "kind": f"ticket_{kind}",
                "entity": "ticket",
                "record_id": str(issue.id),
                **({"extension_id": str(extension_id)} if extension_id else {}),
            }
        },
    )

    transaction.on_commit(publish, robust=True)


def primary_assignee(issue):
    """Decision 7: the oldest active assignee is the basis of calendar and direct manager."""
    row = (
        IssueAssignee.objects.filter(issue=issue, deleted_at__isnull=True, assignee__is_active=True)
        .select_related("assignee")
        .order_by("created_at", "id")
        .first()
    )
    return row.assignee if row else None


def calendar_user(issue):
    from .workflow_engine import company_calendar_user

    stored = (issue.target_calendar or {}).get("user_id")
    if stored:
        user = User.objects.filter(id=stored).first()
        if user:
            return user
    return primary_assignee(issue) or company_calendar_user()


def visible_ticket(workspace, user, issue_id, request=None):
    from .task_visibility import visible_issues

    try:
        rows = visible_issues(Issue.objects.filter(workspace=workspace), user, workspace.slug, request=request)
        return rows.select_related("state", "type", "workspace").get(id=issue_id)
    except (Issue.DoesNotExist, ValueError, TypeError):
        raise NotFound("تیکت پیدا نشد یا اجازهٔ دیدن آن را ندارید.")


def ticket_assigned_to(issue, user):
    assignments = getattr(issue, "current_assignments", None)
    if assignments is not None:
        return any(row.assignee_id == user.id for row in assignments) if assignments else issue.assignee_id == user.id
    rows = IssueAssignee.objects.filter(issue=issue)
    return rows.filter(assignee=user).exists() or (issue.assignee_id == user.id and not rows.exists())


def is_owner(issue, user, request=None):
    """Full (not read-only) relation: creator, assignee, project owner/lead or Issue.ViewAll."""
    from .task_policy import is_workspace_administrator

    if is_workspace_administrator(user, issue.workspace):
        return True
    from .organizational_tasks import can_manage_ticket

    if can_manage_ticket(user, issue, request):
        return True
    if issue.created_by_id == user.id or has_permission(user, issue.workspace, "Issue.ViewAll", request=request):
        return True
    if ticket_assigned_to(issue, user):
        return True
    return bool(issue.project_id) and (
        issue.project.created_by_id == user.id or issue.project.project_lead_id == user.id
    )


def participant_q(user, workspace=None):
    """Decision 6: read-only visibility for extension approvers and referral participants."""
    from .extension_access import can_review

    extension_access = Q(pk__in=[])
    if workspace is not None and can_review(user, workspace):
        extension_access = Q(Exists(WorkflowExtension.objects.filter(issue_id=OuterRef("pk"))))
    return extension_access | Q(
        Exists(
            TicketRoutingDecision.objects.filter(issue_id=OuterRef("pk"), outcome="referred").filter(
                Q(assigned_user=user) | Q(referred_by=user)
            )
        )
    )


def require_owner(issue, user, request=None):
    if not is_owner(issue, user, request):
        raise PermissionDenied("دسترسی شما به این تیکت فقط‌خواندنی است.")


# ---------------------------------------------------------------- ن۲ target duration


def type_minutes(issue):
    if not issue.type_id:
        return None
    return IssueType.objects.filter(id=issue.type_id).values_list("target_minutes", flat=True).first()


def effective_minutes(issue):
    """Ticket override > type default > none."""
    if issue.target_minutes:
        return issue.target_minutes, "ticket"
    minutes = type_minutes(issue)
    return (minutes, "type") if minutes else (None, None)


def _calendar_info(user, start, workspace):
    day = schedule_for(user, start.astimezone(calendar_zone(workspace)).date(), workspace)
    return {
        "source": day.source,
        "source_id": day.source_id,
        "user_id": str(user.id) if user.id and user.id.int else None,
        "builtin": day.builtin,
    }


def _store(issue, **values):
    changed = {key: value for key, value in values.items() if getattr(issue, key) != value}
    if not changed:
        return
    for key, value in changed.items():
        setattr(issue, key, value)
    if {"target_minutes", "assignee_id", "target_date", "start_date"}.intersection(changed):
        issue.save(update_fields=[*changed, "updated_at"])
    else:
        Issue.objects.filter(pk=issue.pk).update(**changed)


def _deadline(issue, user, anchor, minutes):
    if (issue.target_calendar or {}).get("mode") == "elapsed":
        # A card paused after its deadline keeps the overdue balance when resumed.
        return anchor + timedelta(minutes=minutes)
    return add_available_time(user, anchor, max(minutes, 0), issue.workspace)


def on_saved(issue, old_category, created, now=None):
    """Post-save lifecycle (signal): start, close, reopen and restart of the target clock."""
    if issue.is_draft:
        return
    now = now or timezone.now()
    new_category = category_of(issue)
    actor = issue.updated_by_id or issue.created_by_id
    starting = clock_running(issue)
    if not created and old_category is not None and old_category != new_category:
        record(
            issue,
            actor,
            "ticket.category_changed",
            field="status",
            before=CATEGORY_TITLES[old_category],
            after=CATEGORY_TITLES[new_category],
            category_before=old_category,
            category_after=new_category,
        )
    if old_category == DONE and new_category != DONE and not created:
        record(issue, actor, "ticket.reopened", before=CATEGORY_TITLES[DONE], after=CATEGORY_TITLES[new_category])
    stopped = (issue.target_calendar or {}).get("stopped_at")
    if clock_finished(issue):
        if (
            issue.target_anchor_at is not None
            or (issue.target_started_at and not stopped)
            or old_category != new_category
        ):
            _close(issue, actor, now, created)
    elif starting:
        _start(issue, actor, now)
    elif issue.target_started_at and not stopped:
        _pause(issue, now)


def _start(issue, actor, now):
    from .shared_calendar import active

    if active(issue.workspace, now) and (issue.target_calendar or {}).get("mode") != "working":
        _store(issue, target_calendar={**(issue.target_calendar or {}), "mode": "working"})
    if (issue.target_calendar or {}).get("stopped_at"):
        calendar = dict(issue.target_calendar)
        stopped = datetime.fromisoformat(calendar.pop("stopped_at"))
        calendar["paused_seconds"] = calendar.get("paused_seconds", 0) + max(0, (now - stopped).total_seconds())
        _store(issue, target_calendar=calendar)
    if issue.target_anchor_at is not None:
        return  # moving between "in progress" statuses never moves the start (ن۲)
    first = issue.target_started_at is None
    minutes, origin = effective_minutes(issue)
    if first:
        values = {"target_started_at": now}
        if minutes:
            user = primary_assignee(issue)
            from .workflow_engine import company_calendar_user

            user = user or company_calendar_user()
            target = _deadline(issue, user, now, minutes)
            calendar = {
                **(issue.target_calendar or {}),
                **_calendar_info(user, now, issue.workspace),
                "total": minutes,
                "origin": origin,
            }
            calendar["anchor_seconds"] = minutes * 60
            values.update(
                target_anchor_at=now,
                target_anchor_minutes=minutes,
                target_at=target,
                target_calendar=calendar,
            )
        _store(issue, **values)
        record(
            issue,
            actor,
            "ticket.target_started",
            after=iso(issue.target_at, issue.workspace),
            started_at=iso(now, issue.workspace),
            target_minutes=minutes,
            target_origin=origin,
            calendar=issue.target_calendar,
        )
        return
    if issue.target_anchor_minutes is None:
        return
    # Decision 2: after reopening, the remaining working time continues from the restart.
    user = calendar_user(issue)
    previous = issue.target_at
    remaining_seconds = (issue.target_calendar or {}).get("remaining_seconds")
    target = _deadline(
        issue, user, now, remaining_seconds / 60 if remaining_seconds is not None else issue.target_anchor_minutes
    )
    calendar = {
        **(issue.target_calendar or {}),
        "anchor_seconds": remaining_seconds if remaining_seconds is not None else issue.target_anchor_minutes * 60,
    }
    _store(issue, target_calendar=calendar)
    _store(issue, target_anchor_at=now, target_at=target, overdue_flagged_at=None, overdue_reminded_at=None)
    record(
        issue,
        actor,
        "ticket.target_restarted",
        field="target_at",
        before=iso(previous, issue.workspace),
        after=iso(target, issue.workspace),
        remaining_minutes=issue.target_anchor_minutes,
    )


def resume_nonterminal_clocks(workspace=None, now=None):
    """Idempotently repair stopped clocks only on explicitly in-progress work."""
    now = now or timezone.now()
    candidates = Issue.objects.filter(
        clock_open_q(),
        target_started_at__isnull=False,
        target_calendar__has_key="stopped_at",
        is_draft=False,
    )
    if workspace is not None:
        candidates = candidates.filter(workspace=workspace)
    identifiers = list(candidates.values_list("id", flat=True))
    resumed = 0
    for identifier in identifiers:
        with transaction.atomic():
            issue = (
                candidates.select_for_update(skip_locked=True, of=("self",))
                .select_related("state", "workspace")
                .filter(pk=identifier)
                .first()
            )
            if issue is None or not (issue.target_calendar or {}).get("stopped_at"):
                continue
            _start(issue, None, now)
            resumed += 1
    return resumed


def reconcile_ticket_clocks(now=None):
    """Apply the current pause policy to existing tickets without rewriting history."""
    now = now or timezone.now()
    paused = 0
    candidates = (
        Issue.objects.filter(target_started_at__isnull=False, is_draft=False)
        .exclude(clock_open_q())
        .exclude(target_calendar__has_key="stopped_at")
    )
    for identifier in candidates.values_list("id", flat=True).iterator():
        with transaction.atomic():
            issue = (
                candidates.select_for_update(skip_locked=True, of=("self",))
                .select_related("state", "workspace")
                .filter(pk=identifier)
                .first()
            )
            if issue is not None:
                _pause(issue, now)
                paused += 1
    return {"paused": paused, "resumed": resume_nonterminal_clocks(now=now)}


def _pause(issue, now):
    if (issue.target_calendar or {}).get("stopped_at"):
        return
    calendar = {**(issue.target_calendar or {}), "stopped_at": now.isoformat()}
    values = {"target_calendar": calendar}
    if issue.target_anchor_at is not None:
        values.update(target_anchor_at=None, target_anchor_minutes=_remaining(issue, now))
        if calendar.get("mode") == "elapsed" and issue.target_at:
            calendar["remaining_seconds"] = (issue.target_at - now).total_seconds()
        elif issue.target_at:
            from .ticket_clock import clock_snapshots

            calendar["remaining_seconds"] = clock_snapshots([issue], issue.workspace, now)[issue.id]["seconds"]
    _store(issue, **values)


def _remaining(issue, now):
    """Signed working minutes until the deadline (negative = overdue)."""
    if not issue.target_at:
        return None
    if (issue.target_calendar or {}).get("mode") == "elapsed":
        return (issue.target_at - now) // timedelta(minutes=1)
    if (
        (issue.target_calendar or {}).get("mode") == "working"
        and issue.target_anchor_at is not None
        and issue.target_anchor_minutes is not None
    ):
        from .work_time import available_windows, seconds_in

        user = calendar_user(issue)
        seconds = seconds_in(
            available_windows(issue.workspace, [user], issue.target_anchor_at, now).get(user.id, []),
            issue.target_anchor_at,
            now,
        )
        return ((issue.target_calendar or {}).get("anchor_seconds", issue.target_anchor_minutes * 60) - seconds) // 60
    user = calendar_user(issue)
    if now <= issue.target_at:
        return available_minutes_between(user, now, issue.target_at, issue.workspace)
    return -available_minutes_between(user, issue.target_at, now, issue.workspace)


def _close(issue, actor, now, created=False):
    spent = None
    if issue.target_started_at and not (issue.target_calendar or {}).get("stopped_at"):
        remaining = _remaining(issue, now)
        total = (issue.target_calendar or {}).get("total")
        spent = total - remaining if total is not None and remaining is not None else None
        _pause(issue, now)
    if not created:
        record(issue, actor, "ticket.closed", after=CATEGORY_TITLES[DONE], spent_minutes=spent)


def planned_end(issue):
    if issue.target_minutes and issue.target_at:
        return issue.target_at
    return (
        datetime.combine(issue.target_date, time.max, tzinfo=calendar_zone(issue.workspace))
        if issue.target_date
        else issue.target_at
    )


def planned_state(issue, now):
    today = now.astimezone(calendar_zone(issue.workspace)).date()
    if clock_finished(issue):
        return "closed"
    if issue.target_date < today:
        return "overdue"
    if issue.start_date and issue.start_date > today:
        return "not_started"
    return "near_due" if issue.target_date == today else "running"


def schedule_payload(issue):
    start = issue.start_date or issue.created_at.astimezone(calendar_zone(issue.workspace)).date()
    end = issue.target_date
    return {
        "start_date": start.isoformat(),
        "due_date": end.isoformat() if end else None,
        "duration_days": (end - start).days + 1 if end and end >= start else None,
    }


def _set_schedule(issue, actor, data, reason=""):
    """The planned date range and creation-form due date use the same native columns."""
    from rest_framework.fields import DateField

    if not any(key in data for key in ("start_date", "due_date", "days")):
        return False
    field = DateField(allow_null=True)
    start = field.run_validation(data["start_date"]) if "start_date" in data else issue.start_date
    end = field.run_validation(data["due_date"]) if "due_date" in data else issue.target_date
    effective_start = start or issue.created_at.astimezone(calendar_zone(issue.workspace)).date()
    if "days" in data:
        days = data["days"]
        if isinstance(days, bool) or not isinstance(days, int) or not 1 <= days <= 36600:
            raise ValidationError({"days": "تعداد روز باید عدد صحیحی بین ۱ و ۳۶۶۰۰ باشد."})
        computed_end = effective_start + timedelta(days=days - 1)
        if "due_date" in data and end != computed_end:
            raise ValidationError({"days": "تعداد روز با بازهٔ تاریخ شروع و پایان یکسان نیست."})
        end = computed_end
    if end and end < effective_start and ("start_date" in data or "days" in data):
        raise ValidationError({"due_date": "تاریخ پایان نباید پیش از تاریخ شروع باشد."})
    before = {
        "start_date": str(issue.start_date) if issue.start_date else None,
        "due_date": str(issue.target_date) if issue.target_date else None,
    }
    after = {"start_date": str(start) if start else None, "due_date": str(end) if end else None}
    if before == after:
        return False
    issue.start_date, issue.target_date, issue.updated_by = start, end, actor
    issue.save(update_fields=["start_date", "target_date", "updated_at", "updated_by"])
    record(issue, actor, "ticket.deadline_changed", field="due_date", before=before, after=after, reason=reason)
    return True


def can_set_target(workspace, actor, request=None):
    return has_permission(actor, workspace, "Ticket.TargetSet", request=request)


def set_target(workspace, actor, issue_id, data, request=None, now=None):
    """Set or change one ticket's target duration (manager with Ticket.TargetSet, reason required)."""
    now = now or timezone.now()
    if not can_set_target(workspace, actor, request):
        raise PermissionDenied("مجوز تعیین مدت هدف تیکت را ندارید.")
    reason = _reason(data)
    if "duration" in data:
        from .ticket_duration import target_duration_minutes

        data = {**data, "minutes": target_duration_minutes(data["duration"], workspace, actor, now)}
    minutes = ensure_minutes(data.get("minutes"), allow_empty=True) if "minutes" in data else None
    with transaction.atomic():
        visible_ticket(workspace, actor, issue_id, request)
        lock_ticket(workspace.id, issue_id)
        issue = Issue.objects.select_for_update(of=("self",)).select_related("state", "workspace").get(id=issue_id)
        due_changed = _set_schedule(issue, actor, data, reason)
        if "minutes" not in data:
            if not due_changed:
                raise ValidationError({"due_date": "مهلت جدید با مقدار فعلی یکی است."})
            return issue
        before_minutes, before_origin = effective_minutes(issue)
        was_elapsed = (issue.target_calendar or {}).get("mode") == "elapsed"
        if "duration" in data:
            from .shared_calendar import active

            issue.target_calendar = {
                **(issue.target_calendar or {}),
                "mode": "working" if active(workspace, now) else "elapsed",
                "duration_spec": data["duration"],
            }
            Issue.objects.filter(pk=issue.pk).update(target_calendar=issue.target_calendar)
        before_target = issue.target_at
        if issue.target_minutes != minutes:
            issue.target_minutes = minutes
            issue.updated_by = actor
            issue.save(update_fields=["target_minutes", "updated_by", "updated_at"])
        after_minutes, after_origin = effective_minutes(issue)
        if before_minutes == after_minutes and not due_changed and ("duration" not in data or was_elapsed):
            raise ValidationError({"minutes": "مدت هدف جدید با مقدار فعلی یکی است."})
        _retarget(issue, before_minutes, after_minutes, after_origin, now)
        record(
            issue,
            actor,
            "ticket.target_changed",
            field="target_minutes",
            before=before_minutes,
            after=after_minutes,
            reason=reason,
            target_before=iso(before_target, workspace),
            target_after=iso(issue.target_at, workspace),
            origin_before=before_origin,
            origin_after=after_origin,
        )
    return issue


def _retarget(issue, before_minutes, after_minutes, origin, now):
    calendar = dict(issue.target_calendar or {})
    if issue.target_started_at is None:
        return  # not started: the deadline is computed at the first start
    delta = (after_minutes or 0) - (before_minutes or 0)
    if issue.target_anchor_minutes is None:
        # Started without a target: the clock counts from the first start (or waits if closed).
        if not after_minutes:
            return
        user = primary_assignee(issue)
        from .workflow_engine import company_calendar_user

        user = user or company_calendar_user()
        calendar = {
            **calendar,
            **_calendar_info(user, issue.target_started_at, issue.workspace),
            "total": after_minutes,
        }
        values = {"target_anchor_minutes": after_minutes, "target_calendar": {**calendar, "origin": origin}}
        if clock_running(issue):
            values.update(
                target_anchor_at=now,
                target_at=_deadline(
                    issue,
                    user,
                    issue.target_started_at + timedelta(seconds=calendar.get("paused_seconds", 0)),
                    after_minutes,
                ),
            )
        elif calendar.get("stopped_at"):
            stopped = datetime.fromisoformat(calendar["stopped_at"])
            elapsed = max(0, (stopped - issue.target_started_at).total_seconds() - calendar.get("paused_seconds", 0))
            remaining_seconds = after_minutes * 60 - elapsed
            calendar["remaining_seconds"] = remaining_seconds
            values.update(
                target_at=stopped + timedelta(seconds=remaining_seconds), target_anchor_minutes=remaining_seconds // 60
            )
        values["target_calendar"] = {**calendar, "origin": origin}
        _store(issue, **values)
        return
    calendar["total"] = (calendar.get("total") or 0) + delta
    if "anchor_seconds" in calendar:
        calendar["anchor_seconds"] += delta * 60
    calendar["origin"] = origin
    anchor_minutes = issue.target_anchor_minutes + delta
    values = {"target_anchor_minutes": anchor_minutes, "target_calendar": calendar}
    if issue.target_anchor_at is not None:
        values["target_at"] = (
            issue.target_at + timedelta(minutes=delta)
            if calendar.get("mode") == "elapsed" and issue.target_at
            else _deadline(
                issue,
                calendar_user(issue),
                issue.target_anchor_at,
                calendar.get("anchor_seconds", anchor_minutes * 60) / 60,
            )
        )
        values["overdue_flagged_at"] = None
        values["overdue_reminded_at"] = None
    elif issue.target_at and calendar.get("stopped_at"):
        # A changed budget updates the frozen display without restarting a paused ticket.
        calendar["remaining_seconds"] = calendar.get("remaining_seconds", issue.target_anchor_minutes * 60) + delta * 60
        values["target_at"] = issue.target_at + timedelta(minutes=delta)
    _store(issue, **values)


def set_type_target(workspace, actor, type_id, data, request=None):
    """Default target of a ticket type; tickets already started keep their stored deadline."""
    if not has_permission(actor, workspace, "Ticket.TargetSet", request=request):
        raise PermissionDenied("مجوز تعیین مدت هدف تیکت را ندارید.")
    reason = _reason(data)
    minutes = ensure_minutes(data.get("minutes"), allow_empty=True)
    native = IssueType.objects.filter(workspace=workspace, id=type_id).first()
    if native is None:
        raise NotFound("نوع تیکت پیدا نشد.")
    before = native.target_minutes
    IssueType.objects.filter(id=native.id).update(target_minutes=minutes)
    from .entity_records import json_value

    EntityEvent(
        workspace=workspace,
        entity=root_entity(workspace.id),
        event_type="ticket.type_target_changed",
        field="target_minutes",
        before=json_value(before),
        after=json_value(minutes),
        metadata={"issue_type_id": str(native.id), "reason": reason},
    ).save(created_by_id=actor.id)
    native.target_minutes = minutes
    return native


# ---------------------------------------------------------------- ن۴ extension


def extension_recipient(owner, workspace, now=None):
    """Compatibility helper: the routing list is configured through permission grants."""
    recipients = extension_recipients(workspace, owner, owner, {}, now)
    return recipients[0], "دارای مجوز بررسی درخواست افزایش مهلت"


def requester_role(issue, actor, now=None):
    """ "assignee" (primary), "delegate" (active substitute of the primary) or None."""
    from .workflow_engine import acting_delegate

    owner = primary_assignee(issue)
    if owner is None:
        return None, None
    if owner.id == actor.id:
        return "assignee", owner
    delegate = acting_delegate(owner, issue.workspace, now)
    if delegate and delegate.id == actor.id:
        return "delegate", owner
    return None, owner


def _extension_base(issue, actor, now):
    role, owner = requester_role(issue, actor, now)
    if role is None:
        raise PermissionDenied("درخواست تمدید فقط از سوی مسئول تیکت یا جانشین فعال او ممکن است.")
    if clock_finished(issue):
        raise ValidationError("تیکت بسته است و موعدی برای تمدید ندارد.")
    if not issue.target_at or issue.target_anchor_at is None:
        raise ValidationError("برای این تیکت موعدی محاسبه نشده که تمدید شود.")
    return owner


def preview_extension(workspace, actor, issue_id, data, request=None, now=None):
    now = now or timezone.now()
    issue = visible_ticket(workspace, actor, issue_id, request)
    owner = _extension_base(issue, actor, now)
    minutes = _extension_minutes(issue, data)
    recipients = extension_recipients(workspace, actor, owner, data, now)
    approver, why = recipients[0], "تعیین‌شده از تنظیمات دسترسی"
    requested = extension_target(issue, minutes, workspace)
    return {
        "current_target_at": iso(issue.target_at, workspace),
        "current_target_text": fa_moment(issue.target_at, workspace),
        "requested_target_at": iso(requested, workspace),
        "requested_target_text": fa_moment(requested, workspace),
        "minutes": minutes,
        "approver": {"id": str(approver.id), "name": user_name(approver), "relation": why},
        "recipients": [{"id": str(user.id), "name": user_name(user)} for user in recipients],
    }


def extension_recipients(workspace, actor, owner, data, now):
    from .extension_access import reviewers

    users = list(reviewers(workspace, now).exclude(id__in={actor.id, owner.id}))
    if not users:
        raise ValidationError(
            {
                "recipient_ids": "هیچ بررسی‌کننده‌ای تنظیم نشده است؛ ادمین باید مجوز «دریافت، مشاهده و بررسی درخواست افزایش مهلت تیکت» را به فرد یا نقش موردنظر بدهد."
            }
        )
    return users


def extension_target(issue, minutes, workspace):
    if (issue.target_calendar or {}).get("mode") == "elapsed":
        return issue.target_at + timedelta(minutes=minutes)
    return add_available_time(calendar_user(issue), issue.target_at, minutes, workspace)


def _extension_minutes(issue, data):
    if "duration" in data:
        from .ticket_duration import target_duration_minutes

        return ensure_minutes(
            target_duration_minutes(
                data["duration"], issue.workspace, calendar_user(issue), issue.target_at or timezone.now()
            )
        )
    return ensure_minutes(data.get("minutes"))


def request_extension(workspace, actor, issue_id, data, request=None, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        visible_ticket(workspace, actor, issue_id, request)
        lock_ticket(workspace.id, issue_id)
        issue = Issue.objects.select_for_update(of=("self",)).select_related("state", "workspace").get(id=issue_id)
        owner = _extension_base(issue, actor, now)
        minutes = _extension_minutes(issue, data)
        reason = _reason(data)
        if WorkflowExtension.objects.filter(issue=issue, status=WorkflowExtension.Status.PENDING).exists():
            raise ValidationError("یک درخواست تمدید باز برای این تیکت وجود دارد.")
        recipients = extension_recipients(workspace, actor, owner, data, now)
        approver = recipients[0]
        requested = extension_target(issue, minutes, workspace)
        row = WorkflowExtension.objects.create(
            issue=issue,
            scope=WorkflowExtension.Scope.TICKET,
            requested_by=actor,
            previous_target_at=issue.target_at,
            requested_target_at=requested,
            minutes=minutes,
            reason=reason,
            approver=approver,
        )
        row.recipients.set(recipients)
        record(
            issue,
            actor,
            "ticket.extension_requested",
            field="target_at",
            before=iso(issue.target_at, workspace),
            after=iso(requested, workspace),
            reason=reason,
            extension_id=str(row.id),
            minutes=minutes,
            approver_id=str(approver.id),
            approver_name=user_name(approver),
        )
        _notify(
            issue,
            [recipient.id for recipient in recipients],
            actor.id,
            "درخواست تمدید موعد تیکت",
            f"{user_name(actor)} برای «{issue.name}» {minutes} دقیقهٔ کاری تمدید خواسته است (تا {fa_moment(requested, workspace)}).",
            "extension",
            extension_id=row.id,
        )
    return row


def approver_ok(actor, extension, workspace, request=None, now=None):
    """Live grants authorize review; stored recipients never preserve revoked access."""
    from .extension_access import can_review

    issue = extension_ticket(extension, workspace)
    if issue is None:
        return False
    from .project_visibility import project_scoped_rows

    if not project_scoped_rows(Issue.objects.filter(pk=issue.pk), actor, workspace).exists():
        return False
    owner_ids = {extension.requested_by_id}
    primary = primary_assignee(issue)
    if primary:
        owner_ids.add(primary.id)
    return can_review(actor, workspace, excluded_ids=owner_ids, now=now)


def requester_can_view_extension_result(actor, extension, workspace):
    """The requester may read their decision while they retain project membership."""
    if extension.requested_by_id != actor.pk or extension.status not in {
        WorkflowExtension.Status.APPROVED,
        WorkflowExtension.Status.REJECTED,
    }:
        return False
    issue = extension_ticket(extension, workspace)
    if issue is None or not WorkspaceMember.objects.filter(
        workspace=workspace, member=actor, is_active=True, member__is_active=True
    ).exists():
        return False
    from .project_visibility import project_scoped_rows

    return project_scoped_rows(Issue.objects.filter(pk=issue.pk), actor, workspace).exists()


def extension_ticket(extension, workspace):
    if extension.issue_id:
        return extension.issue if extension.issue.workspace_id == workspace.id else None
    if extension.step_run_id:
        instance = extension.step_run.instance
        if instance.workspace_id == workspace.id and instance.entity.adapter in {"ticket", "task"}:
            return Issue.objects.filter(workspace=workspace, pk=instance.record_id).first()
    return None


def decide_extension(workspace, actor, extension_id, data, request=None, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        try:
            extension = WorkflowExtension.objects.select_related("step_run__instance__entity").get(
                Q(issue__workspace=workspace)
                | Q(
                    step_run__instance__workspace=workspace, step_run__instance__entity__adapter__in=["ticket", "task"]
                ),
                id=extension_id,
            )
        except (WorkflowExtension.DoesNotExist, ValueError, TypeError):
            raise NotFound("درخواست تمدید پیدا نشد.")
        if not extension.issue_id:
            from . import workflow_actions, workflow_engine

            instance = WorkflowInstance.objects.select_for_update().get(pk=extension.step_run.instance_id)
            extension = WorkflowExtension.objects.select_for_update().get(pk=extension.pk)
            if not approver_ok(actor, extension, workspace, request, now):
                raise PermissionDenied("مجوز بررسی این درخواست افزایش مهلت را ندارید.")
            if "duration" in data or "minutes" in data:
                minutes = _extension_minutes(extension_ticket(extension, workspace), data)
                previous = (
                    extension.step_run.target_at
                    if extension.scope == WorkflowExtension.Scope.STEP
                    else instance.target_at
                )
                extension.minutes = minutes
                extension.requested_target_at = workflow_engine.add_deadline_time(
                    extension.step_run.assignee, previous, minutes, workspace
                )
                extension.save(update_fields=["minutes", "requested_target_at", "updated_at"])
            return workflow_actions.decide_extension(
                workspace, actor, extension_id, {**data, "revision": instance.revision}, request, now
            )
        extension = WorkflowExtension.objects.select_for_update().get(pk=extension.pk)
        issue = (
            Issue.objects.select_for_update(of=("self",))
            .select_related("state", "workspace")
            .get(id=extension.issue_id)
        )
        extension.issue = issue
        if extension.status != WorkflowExtension.Status.PENDING:
            raise ValidationError("این درخواست تمدید قبلاً بررسی شده است.")
        if not approver_ok(actor, extension, workspace, request, now):
            raise PermissionDenied(
                "مجوز بررسی درخواست افزایش مهلت را ندارید یا خودتان مسئول/درخواست‌کنندهٔ این تیکت هستید."
            )
        approve = data.get("approve")
        if not isinstance(approve, bool):
            raise ValidationError({"approve": "تأیید یا رد درخواست را مشخص کنید."})
        reason = _reason(data, required=not approve)
        extension.status = WorkflowExtension.Status.APPROVED if approve else WorkflowExtension.Status.REJECTED
        extension.decided_by, extension.decided_at, extension.decision_reason = actor, now, reason
        extension.save()
        before = issue.target_at
        if approve:
            if clock_finished(issue) or not issue.target_at:
                raise ValidationError("تیکت بسته است یا موعد ندارد؛ تمدید قابل اعمال نیست.")
            if "minutes" in data or "duration" in data:
                extension.minutes = _extension_minutes(issue, data)
                extension.requested_target_at = extension_target(issue, extension.minutes, workspace)
                extension.save(update_fields=["minutes", "requested_target_at", "updated_at"])
            # The new deadline is computed on the deadline in force at decision time.
            target = extension_target(issue, extension.minutes or 0, workspace)
            if not extension.minutes:
                target = extension.requested_target_at
            calendar = dict(issue.target_calendar or {})
            calendar["total"] = (calendar.get("total") or 0) + (extension.minutes or 0)
            if "anchor_seconds" in calendar:
                calendar["anchor_seconds"] += (extension.minutes or 0) * 60
            calendar.pop("duration_spec", None)
            if calendar.get("remaining_seconds") is not None:
                calendar["remaining_seconds"] += (extension.minutes or 0) * 60
            _store(
                issue,
                target_at=target,
                target_anchor_minutes=(issue.target_anchor_minutes or 0) + (extension.minutes or 0),
                target_minutes=(issue.target_minutes or effective_minutes(issue)[0] or 0) + (extension.minutes or 0),
                target_calendar=calendar,
                overdue_flagged_at=None,
                overdue_reminded_at=None,
            )
        record(
            issue,
            actor,
            "ticket.extension_approved" if approve else "ticket.extension_rejected",
            field="target_at",
            before=iso(before, workspace),
            after=iso(issue.target_at, workspace),
            reason=reason,
            extension_id=str(extension.id),
            minutes=extension.minutes,
        )
        _notify(
            issue,
            [extension.requested_by_id],
            actor.id,
            "نتیجهٔ درخواست تمدید",
            "درخواست تمدید شما تأیید شد." if approve else f"درخواست تمدید شما رد شد: {reason}",
            "extension",
            extension_id=extension.id,
        )
    return extension


def pending_extensions_for(actor, workspace, now=None, *, status="pending"):
    """Inbox rows: pending ticket extensions this person may decide."""
    rows = (
        WorkflowExtension.objects.filter(
            Q(issue__workspace=workspace)
            | Q(step_run__instance__workspace=workspace, step_run__instance__entity__adapter__in=["ticket", "task"])
        )
        .select_related("issue", "requested_by", "approver", "step_run__instance__entity", "step_run__assignee")
        .prefetch_related("recipients")
    )
    if status != "all":
        rows = rows.filter(status=status)
    return [row for row in rows if approver_ok(actor, row, workspace, now=now)]


# ---------------------------------------------------------------- ن۵ delay


def is_overdue(issue, now=None):
    now = now or timezone.now()
    if issue.recorded_work and not clock_running(issue):
        return bool(issue.recorded_work["late_seconds"])
    if issue.target_date and not effective_minutes(issue)[0]:
        return planned_state(issue, now) == "overdue"
    return bool(
        issue.target_at and issue.target_anchor_at is not None and clock_running(issue) and now > issue.target_at
    )


def delay_report(workspace, actor, issue_id, data, request=None, now=None):
    """Append-only report; its expected time is an estimate and never moves the official deadline."""
    now = now or timezone.now()
    with transaction.atomic():
        visible_ticket(workspace, actor, issue_id, request)
        lock_ticket(workspace.id, issue_id)
        issue = Issue.objects.select_for_update(of=("self",)).select_related("state", "workspace").get(id=issue_id)
        role, _ = requester_role(issue, actor, now)
        if role is None:
            raise PermissionDenied("گزارش تأخیر فقط از سوی مسئول تیکت یا جانشین فعال او ممکن است.")
        if not is_overdue(issue, now):
            raise ValidationError("این تیکت هنوز از موعد نگذشته است.")
        reason = _reason(data)
        progress = _reason(data, key="progress")
        expected = _moment(data.get("expected_at"), "expected_at", workspace)
        if expected <= now:
            raise ValidationError({"expected_at": "زمان پایان جدید باید در آینده باشد."})
        report = WorkflowDelayReport.objects.create(
            issue=issue,
            reporter=actor,
            reason=reason,
            progress=progress,
            expected_at=expected,
            target_at=issue.target_at,
        )
        record(
            issue,
            actor,
            "ticket.delay_reported",
            reason=reason,
            progress=progress,
            expected_at=iso(expected, workspace),
            target_at=iso(issue.target_at, workspace),
            report_id=str(report.id),
        )
    return report


def mark_overdue(now=None):
    """Periodic (celery beat): flag overdue tickets once per deadline and remind once a day (decision 9).

    Idempotent: the flag/reminder columns are set under a row lock with skip_locked,
    so a second run in the same window does nothing. Never changes status.
    """
    from .workflow_engine import managers_of

    now = now or timezone.now()
    flagged = reminded = 0
    candidates = (
        Issue.objects.filter(overdue_q(now), deleted_at__isnull=True, is_draft=False)
        .filter(Q(overdue_flagged_at__isnull=True) | Q(overdue_reminded_at__lt=now - timedelta(days=1)))
        .values_list("id", flat=True)[:2000]
    )
    for issue_id in list(candidates):
        with transaction.atomic():
            issue = (
                Issue.objects.select_for_update(skip_locked=True, of=("self",))
                .select_related("state", "workspace")
                .filter(id=issue_id)
                .first()
            )
            if issue is None or not is_overdue(issue, now):
                continue
            first = issue.overdue_flagged_at is None
            if not first and issue.overdue_reminded_at and issue.overdue_reminded_at >= now - timedelta(days=1):
                continue
            reported = WorkflowDelayReport.objects.filter(issue=issue, target_at=issue.target_at).exists()
            if not first and reported:
                continue
            owner = primary_assignee(issue)
            receivers = [owner.id] if owner else []
            if owner and first:
                _, direct, _ = managers_of(owner, issue.workspace)
                if direct:
                    receivers.append(direct[0])
            values = {"overdue_reminded_at": now}
            if first:
                values["overdue_flagged_at"] = now
            _store(issue, **values)
            if first:
                record(issue, None, "ticket.overdue_flagged", target_at=iso(issue.target_at, issue.workspace))
                flagged += 1
            else:
                reminded += 1
            _notify(
                issue,
                receivers,
                None,
                "موعد تیکت گذشته است",
                f"موعد «{issue.name}» ({fa_moment(issue.target_at, issue.workspace)}) گذشته است؛ "
                "دلیل تأخیر، وضعیت پیشرفت و زمان پایان جدید را ثبت کنید.",
                "overdue",
            )
    return {"flagged": flagged, "reminded": reminded}


# ---------------------------------------------------------------- ن۳ display payload


def deadline_payload(issue, viewer, request=None, now=None):
    now = now or timezone.now()
    workspace = issue.workspace
    minutes, origin = effective_minutes(issue)
    category = category_of(issue)
    calendar = issue.target_calendar or {}
    pending = (
        WorkflowExtension.objects.filter(issue=issue, status=WorkflowExtension.Status.PENDING)
        .select_related("approver", "requested_by")
        .first()
    )
    history = WorkflowExtension.objects.filter(issue=issue).select_related("approver", "decided_by", "requested_by")
    last_report = (
        WorkflowDelayReport.objects.filter(issue=issue).select_related("reporter").order_by("-created_at").first()
    )
    remaining = _remaining(issue, now) if issue.target_anchor_at is not None else issue.target_anchor_minutes
    total = calendar.get("total")
    if clock_finished(issue) and issue.target_started_at:
        state = "closed"
    elif issue.target_started_at and not clock_running(issue):
        state = "paused"
    elif not minutes and not issue.target_at:
        state = "none"
    elif issue.target_anchor_at is None:
        state = "not_started"
    elif remaining is not None and remaining < 0 or is_overdue(issue, now):
        state = "overdue"
    elif remaining is not None and total and remaining <= total * NEAR_DUE_PERCENT / 100:
        state = "near_due"
    else:
        state = "running"
    if issue.target_date and not minutes and state not in {"paused", "closed"}:
        state = planned_state(issue, now)
    role, _ = requester_role(issue, viewer, now)
    source = calendar.get("source")
    from .ticket_clock import clock_snapshots

    clock = clock_snapshots([issue], workspace, now).get(issue.id)
    spent = None
    if state == "closed" and total is not None and issue.target_anchor_minutes is not None:
        spent = total - issue.target_anchor_minutes
    work = issue.recorded_work
    if work and not clock_running(issue):
        spent = work["seconds"] / 60
    return {
        "state": state,
        "clock_mode": calendar.get("mode"),
        "clock": clock,
        "duration_spec": calendar.get("duration_spec"),
        "server_now": now.isoformat(),
        "stopped_at": calendar.get("stopped_at") if state in {"closed", "paused"} else None,
        "clock_started_at": iso(
            issue.target_started_at + timedelta(seconds=calendar.get("paused_seconds", 0)), workspace
        )
        if issue.target_started_at
        else None,
        "category": category,
        "category_title": CATEGORY_TITLES[category],
        **schedule_payload(issue),
        "target_minutes": minutes,
        "target_origin": origin,
        "ticket_minutes": issue.target_minutes,
        "type_minutes": type_minutes(issue),
        "total_minutes": total,
        "started_at": iso(issue.target_started_at, workspace),
        "started_text": fa_moment(issue.target_started_at, workspace),
        "target_at": iso(issue.target_at if minutes else planned_end(issue), workspace),
        "target_text": fa_moment(issue.target_at if minutes else planned_end(issue), workspace),
        "remaining_minutes": remaining if remaining is None or remaining >= 0 else 0,
        "overdue_minutes": work["late_seconds"] / 60 if work and not clock_running(issue) else (
            -remaining if remaining is not None and remaining < 0 else 0
        ),
        "spent_minutes": spent,
        "calendar": {
            "source": source,
            "label": CALENDAR_LABELS.get(source, ""),
            "help": CALENDAR_HELP.get(source, ""),
            "source_id": calendar.get("source_id"),
            "builtin": calendar.get("builtin", False),
        },
        "overdue_flagged_at": iso(issue.overdue_flagged_at, workspace),
        "pending_extension": serialize_extension(pending, workspace) if pending else None,
        "extensions": [serialize_extension(row, workspace) for row in history],
        "last_delay_report": serialize_report(last_report, workspace) if last_report else None,
        "delay_report_needed": state == "overdue"
        and not WorkflowDelayReport.objects.filter(issue=issue, target_at=issue.target_at).exists(),
        "can": {
            "set_target": can_set_target(workspace, viewer, request),
            "request_extension": role is not None and state in {"running", "near_due", "overdue"} and pending is None,
            "report_delay": role is not None and state == "overdue",
            "decide_extension": bool(pending and approver_ok(viewer, pending, workspace, request, now)),
        },
        "why": {
            "request_extension": (
                "فقط مسئول تیکت یا جانشین فعال او می‌تواند تمدید بخواهد."
                if role is None
                else "یک درخواست تمدید در انتظار تأیید است."
                if pending
                else "موعدی برای تمدید محاسبه نشده است."
                if state not in {"running", "near_due", "overdue"}
                else ""
            ),
            "report_delay": (
                "فقط مسئول تیکت یا جانشین فعال او گزارش تأخیر ثبت می‌کند."
                if role is None
                else "گزارش تأخیر فقط پس از گذشتن موعد لازم است."
                if state != "overdue"
                else ""
            ),
        },
    }


def serialize_extension(row, workspace):
    return {
        "id": str(row.id),
        "status": row.status,
        "status_title": row.get_status_display(),
        "minutes": row.minutes,
        "reason": row.reason,
        "decision_reason": row.decision_reason,
        "previous_target_at": iso(row.previous_target_at, workspace),
        "previous_target_text": fa_moment(row.previous_target_at, workspace),
        "requested_target_at": iso(row.requested_target_at, workspace),
        "requested_target_text": fa_moment(row.requested_target_at, workspace),
        "requested_by": user_name(row.requested_by),
        "approver": user_name(row.approver),
        "decided_by": user_name(row.decided_by),
        "decided_at": iso(row.decided_at, workspace),
        "created_at": iso(row.created_at, workspace),
    }


def serialize_report(row, workspace):
    return {
        "id": str(row.id),
        "reason": row.reason,
        "progress": row.progress,
        "expected_at": iso(row.expected_at, workspace),
        "expected_text": fa_moment(row.expected_at, workspace),
        "target_at": iso(row.target_at, workspace),
        "reporter": user_name(row.reporter),
        "created_at": iso(row.created_at, workspace),
    }


# ---------------------------------------------------------------- ن۹ manual referral


def _active_referral(issue):
    return (
        TicketRoutingDecision.objects.filter(
            issue=issue, outcome=TicketRoutingDecision.Outcome.REFERRED, response=TicketRoutingDecision.Response.PENDING
        )
        .select_related("assigned_user", "referred_by")
        .order_by("-created_at")
        .first()
    )


def _replace_assignee(issue, user):
    rows = IssueAssignee.objects.filter(issue=issue, deleted_at__isnull=True)
    previous = list(rows.values_list("assignee_id", flat=True))
    for row in rows.exclude(assignee=user):
        row.delete()
    IssueAssignee.objects.get_or_create(
        issue=issue,
        assignee=user,
        deleted_at__isnull=True,
        defaults={"workspace_id": issue.workspace_id, "project_id": issue.project_id},
    )
    if not issue.project_id:
        Issue.objects.filter(pk=issue.pk).update(assignee=user)
    TicketRoleQueueEntry.objects.filter(issue=issue, status="open").update(status="closed")
    issue.refresh_from_db()
    return previous


def _member(workspace, user_id):
    from plane.db.models import WorkspaceMember

    try:
        row = WorkspaceMember.objects.select_related("member").get(
            workspace=workspace, member_id=user_id, is_active=True, member__is_active=True, member__is_bot=False
        )
    except (WorkspaceMember.DoesNotExist, ValueError, TypeError):
        raise ValidationError({"user_id": "گیرنده باید عضو فعال شرکت باشد."})
    return row.member


def _check_project_member(issue, user):
    from plane.db.models import User
    from .project_assignment import validate_project_recipients

    if issue.project_id:
        subjects = set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True))
        if issue.created_by_id:
            subjects.add(issue.created_by_id)
        try:
            validate_project_recipients(
                issue.workspace, issue.project_id, [user.pk], subjects=[User(pk=uid) for uid in subjects]
            )
        except ValidationError as exc:
            raise ValidationError(
                {"user_id": "گیرنده باید عضو فعال پروژه یا مدیر سازمانی مرتبط با این تیکت باشد."}
            ) from exc


def can_refer_to(workspace, actor, target, request=None, *, administrator=None):
    """Referral is independent of organization rank; membership is checked separately."""
    return True  # Active workspace/project membership is validated by the caller.


def referral_capabilities(issue, actor, request=None):
    """Use the same action policy for the ticket card and referral writes.

    Callers must establish record visibility first. A deadline grant augments
    referral access; it does not depend on the name or kind of the user's role.
    """
    from .organizational_tasks import can_manage_ticket
    from .task_policy import is_workspace_administrator

    administrator = is_workspace_administrator(actor, issue.workspace)
    assigned = ticket_assigned_to(issue, actor)
    can_route = administrator or assigned or (
        has_permission(actor, issue.workspace, "Routing.Route", request=request)
        and (
            is_owner(issue, actor, request)
            or has_permission(actor, issue.workspace, "Routing.Queue.ViewAll", request=request)
        )
    )
    return {
        "refer": can_route,
        "refer_with_deadline": can_route
        and has_permission(actor, issue.workspace, "Ticket.TargetSet", request=request),
        "replace_referral": administrator or can_manage_ticket(actor, issue, request),
    }


def page_referral_capabilities(issues, workspace, actor, request=None):
    """Authorize an already-visible, hydrated page without per-row queries."""
    from types import SimpleNamespace
    from .organizational_tasks import manager_ticket_q, manager_scope
    from .task_policy import is_workspace_administrator

    issues = list(issues)
    if not issues:
        return {}
    request = request if request is not None else SimpleNamespace()
    identifiers = [issue.id for issue in issues]
    managed = set()
    administrator = is_workspace_administrator(actor, workspace)
    if not administrator and manager_scope(actor, workspace, request):
        managed = set(Issue.objects.filter(workspace=workspace, id__in=identifiers)
                      .filter(manager_ticket_q(actor, workspace, request)).values_list("id", flat=True))
    cache = getattr(request, "_crm_unit_ticket_actions", {})
    if not administrator:
        for issue in issues:
            cache[(str(actor.pk), str(issue.pk))] = issue.pk in managed
    request._crm_unit_ticket_actions = cache
    pending = set(TicketRoutingDecision.objects.filter(
        issue_id__in=identifiers, outcome=TicketRoutingDecision.Outcome.REFERRED,
        response=TicketRoutingDecision.Response.PENDING,
    ).values_list("issue_id", flat=True))
    return {issue.id: {**referral_capabilities(issue, actor, request), "has_pending_referral": issue.id in pending}
            for issue in issues}


def refer(workspace, actor, issue_id, data, request=None, previous=None, *, reclaim=False):
    """Manual referral assigns the target immediately without a separate acceptance."""
    set_deadline = data.get("set_deadline", False)
    if not isinstance(set_deadline, bool):
        raise ValidationError({"set_deadline": "نوع عملیات مهلت و ارجاع معتبر نیست."})
    if any(key in data for key in ("start_date", "due_date", "days")) or (
        any(key in data for key in ("target_minutes", "target_duration")) and not set_deadline
    ):
        raise ValidationError("مهلت انجام را فقط از باکس مهلت انجام تغییر دهید.")
    progress = data.get("progress_percent")
    if "progress_percent" in data and (
        isinstance(progress, bool) or not isinstance(progress, int) or not 0 <= progress <= 100
    ):
        raise ValidationError({"progress_percent": "درصد پیشرفت باید عدد صحیح بین صفر و صد باشد."})
    from .task_policy import validate_other_assignees

    reason = _reason(data, required=False)
    with transaction.atomic():
        lock_ticket(workspace.id, issue_id)
        visible_ticket(workspace, actor, issue_id, request)
        issue = Issue.objects.select_for_update(of=("self",)).select_related("workspace", "state").get(id=issue_id)
        check_ticket_revision(issue, data)
        pending = _active_referral(issue)
        capabilities = referral_capabilities(issue, actor, request)
        if reclaim:
            from .ticket_reclaim import can_reclaim

            if not can_reclaim(issue, actor, allow_current=True) or str(data.get("user_id")) != str(actor.id):
                raise PermissionDenied(
                    "فقط مدیر سامانه یا مسئول پروژه‌ای که این تیکت را ارجاع داده می‌تواند آن را پس بگیرد."
                )
            current = set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True))
            if current == {actor.id} or (not current and issue.assignee_id == actor.id):
                return pending
            if pending is not None:
                pending.response = TicketRoutingDecision.Response.FORWARDED
                pending.responded_at = timezone.now()
                pending.details = {**(pending.details or {}), "reclaimed_by": str(actor.id)}
                pending.save(update_fields=["response", "responded_at", "details", "updated_at"])
        if previous is None:
            if not (capabilities["refer"] or reclaim):
                raise PermissionDenied("فقط مسئول تیکت یا مدیر دارای مجوز ارجاع می‌تواند تیکت را ارجاع دهد.")
            if pending is not None and not reclaim:
                if not capabilities["replace_referral"]:
                    raise ValidationError("این تیکت یک ارجاع در انتظار پاسخ دارد.")
                pending.response = TicketRoutingDecision.Response.FORWARDED
                pending.responded_at = timezone.now()
                pending.save(update_fields=["response", "responded_at", "updated_at"])
        target = _member(workspace, data.get("user_id"))
        from .organizational_tasks import can_manage_ticket

        organization_manager = can_manage_ticket(actor, issue, request)
        receivers = set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True))
        if not receivers and issue.assignee_id:
            receivers.add(issue.assignee_id)
        if organization_manager and target.id in receivers:
            raise ValidationError({"user_id": "گیرندهٔ جدید باید با گیرندهٔ فعلی متفاوت باشد."})
        validate_other_assignees(actor, workspace, [target.id])
        if not can_refer_to(workspace, actor, target, request):
            raise ValidationError({"user_id": "یک عضو دیگر را به عنوان گیرنده انتخاب کنید."})
        from .production_deadline import require_production_deadline

        _set_schedule(issue, actor, data, reason)
        if set_deadline:
            if not capabilities["refer_with_deadline"]:
                raise PermissionDenied("برای تعیین مهلت همراه ارجاع، مجوز ارجاع و تعیین مهلت لازم است.")
            if "target_duration" in data:
                from .ticket_duration import target_duration_minutes

                minutes = ensure_minutes(target_duration_minutes(data["target_duration"], workspace, target))
            else:
                minutes = ensure_minutes(data.get("target_minutes"))
            before_minutes, before_origin = effective_minutes(issue)
            if issue.target_minutes != minutes:
                issue.target_minutes = minutes
                issue.updated_by = actor
                issue.save(update_fields=["target_minutes", "updated_by", "updated_at"])
            after_minutes, after_origin = effective_minutes(issue)
            if before_minutes != after_minutes:
                calendar = dict(issue.target_calendar or {})
                from .shared_calendar import active

                calendar["mode"] = "working" if active(workspace, timezone.now()) else "elapsed"
                _store(issue, target_calendar=calendar)
                _retarget(issue, before_minutes, after_minutes, after_origin, timezone.now())
                record(
                    issue,
                    actor,
                    "ticket.target_changed",
                    field="target_minutes",
                    before=before_minutes,
                    after=after_minutes,
                    reason=reason,
                    origin_before=before_origin,
                    origin_after=after_origin,
                )
        require_production_deadline(
            workspace,
            [target.id],
            minutes=effective_minutes(issue)[0],
            due_date=issue.target_date,
        )
        from .workflow_actions import ticket_referral

        entity = root_entity(workspace.id)
        workflow_handled = entity is not None and ticket_referral(
            entity,
            issue,
            actor,
            target,
            reason,
            request,
            data.get("workflow_transition"),
            advance=not reclaim,
        )
        _check_project_member(issue, target)
        status_value = data.get("status")
        if status_value is not None:
            status = status_payload(issue, actor, request)
            if str(status_value) != str(status["current"]):
                if workflow_handled:
                    raise ValidationError(
                        {"status": "وضعیت پس از ارجاع را مرحلهٔ مقصد گردش‌کار تعیین می‌کند؛ وضعیت دیگری ارسال نکنید."}
                    )
                if not status["can_change"] or not any(
                    option["id"] == str(status_value) for option in status["options"]
                ):
                    raise ValidationError({"status": "تغییر وضعیت به این مقدار مجاز نیست."})
                from .entity_records import save_record

                entity = root_entity(workspace.id)
                save_record(
                    entity,
                    actor,
                    {"revision": issue.revision, "values": {status["field"]: str(status_value)}},
                    request=request,
                    identifier=issue.id,
                )
                issue.refresh_from_db()
        before = list(receivers) if workflow_handled else _replace_assignee(issue, target)
        if progress is not None and issue.progress_percent != progress:
            issue.progress_percent = progress
            issue.updated_by = actor
            issue.save(update_fields=["progress_percent", "updated_by", "updated_at"])
        decision = TicketRoutingDecision.objects.create(
            issue=issue,
            outcome=TicketRoutingDecision.Outcome.REFERRED,
            assigned_user=target,
            referred_by=actor,
            previous=previous,
            method="manual",
            reason=reason,
            response=TicketRoutingDecision.Response.ACCEPTED,
            responded_at=timezone.now(),
            details={
                "previous_assignees": [str(x) for x in before],
                "reclaimed": reclaim,
                "progress_percent": issue.progress_percent,
                "status": status_payload(issue, actor, request),
                "due_date": str(issue.target_date) if issue.target_date else None,
            },
        )
        record(
            issue,
            actor,
            "ticket.referred",
            field="assignee",
            before=[str(x) for x in before],
            after=[str(target.id)],
            reason=reason,
            decision_id=str(decision.id),
            to_name=user_name(target),
            status=status_payload(issue, actor, request),
        )
        _notify(
            issue,
            [target.id],
            actor.id,
            "تیکت به شما ارجاع شد",
            f"«{issue.name}»" + (f" — {reason}" if reason else ""),
            "referral",
        )
        if reclaim:
            _notify(issue, before, actor.id, "تیکت توسط فرستنده پس گرفته شد", f"«{issue.name}»", "referral")
    return decision


def respond_referral(workspace, actor, issue_id, data, request=None):
    """accept / reject (back to the referrer) / forward (a new referral)."""
    action = data.get("action")
    if action not in {"accept", "reject", "forward"}:
        raise ValidationError({"action": "اقدام معتبر نیست."})
    with transaction.atomic():
        visible_ticket(workspace, actor, issue_id, request)
        lock_ticket(workspace.id, issue_id)
        issue = Issue.objects.select_for_update(of=("self",)).select_related("workspace", "state").get(id=issue_id)
        check_ticket_revision(issue, data)
        decision = _active_referral(issue)
        if decision is None:
            raise ValidationError("ارجاعی در انتظار پاسخ برای این تیکت نیست.")
        if decision.assigned_user_id != actor.id:
            raise PermissionDenied("فقط گیرندهٔ ارجاع می‌تواند به آن پاسخ دهد.")
        reason = _reason(data, required=action == "reject")
        now = timezone.now()
        if action == "forward":
            TicketRoutingDecision.objects.filter(id=decision.id).update(
                response=TicketRoutingDecision.Response.FORWARDED, responded_at=now, response_reason=reason
            )
            return refer(
                workspace,
                actor,
                issue.id,
                {
                    "user_id": data.get("user_id"),
                    "reason": reason,
                    "status": data.get("status"),
                    "workflow_transition": data.get("workflow_transition"),
                    **{key: data[key] for key in ("start_date", "due_date", "days", "target_minutes") if key in data},
                },
                request,
                decision,
            )
        if action == "accept":
            TicketRoutingDecision.objects.filter(id=decision.id).update(
                response=TicketRoutingDecision.Response.ACCEPTED, responded_at=now, response_reason=reason
            )
            record(issue, actor, "ticket.referral_accepted", reason=reason, decision_id=str(decision.id))
            return decision
        referrer = decision.referred_by
        if referrer is None or not referrer.is_active:
            raise ValidationError("ارجاع‌دهنده دیگر فعال نیست؛ تیکت را به فرد دیگری ارجاع دهید.")
        TicketRoutingDecision.objects.filter(id=decision.id).update(
            response=TicketRoutingDecision.Response.REJECTED, responded_at=now, response_reason=reason
        )
        _check_project_member(issue, referrer)
        _replace_assignee(issue, referrer)
        record(
            issue,
            actor,
            "ticket.referral_rejected",
            field="assignee",
            before=[str(actor.id)],
            after=[str(referrer.id)],
            reason=reason,
            decision_id=str(decision.id),
            to_name=user_name(referrer),
        )
        _notify(
            issue, [referrer.id], actor.id, "ارجاع تیکت رد شد", f"«{issue.name}» به شما برگشت: {reason}", "referral"
        )
    return decision


def referral_chain(issue):
    workspace = issue.workspace
    return [
        {
            "id": str(row.id),
            "outcome": row.outcome,
            "method": row.method,
            "rule": row.rule.name if row.rule_id else "",
            "to": user_name(row.assigned_user),
            "to_id": str(row.assigned_user_id) if row.assigned_user_id else None,
            "by": user_name(row.referred_by),
            "reason": row.reason,
            "details": row.details,
            "response": row.response,
            "response_title": row.get_response_display() if row.response else "",
            "response_reason": row.response_reason,
            "responded_at": iso(row.responded_at, workspace),
            "created_at": iso(row.created_at, workspace),
            "created_text": fa_moment(row.created_at, workspace),
        }
        for row in issue.routing_decisions.select_related("assigned_user", "referred_by", "rule").order_by("created_at")
    ]


# ---------------------------------------------------------------- ن۱۲ first-contact resolution


def _close_ticket(issue, actor):
    entity = root_entity(issue.workspace_id)
    if entity is not None and issue.project_id is None:
        from .entity_records import apply_workflow_status

        apply_workflow_status(entity, actor, issue.id, "done")
        return
    if issue.project_id:
        state = (
            State.objects.filter(workspace_id=issue.workspace_id, project_id=issue.project_id, semantic_code="done")
            .order_by("sequence", "id")
            .first()
        )
        if state is None:
            raise ValidationError("پروژهٔ این تیکت وضعیت «انجام‌شده» ندارد.")
        issue.state = state
    else:
        issue.status = "done"
    issue.updated_by = actor
    issue.save()


def contact_resolve(workspace, actor, issue_id, data, request=None, now=None):
    """Record a first contact on the ticket's own history; solved → closed, not solved → normal routing."""
    from .workflow_engine import contact_channels

    now = now or timezone.now()
    issue = visible_ticket(workspace, actor, issue_id, request)
    require_owner(issue, actor, request)
    if category_of(issue) == DONE:
        raise ValidationError("تیکت بسته است.")
    channels = {row["code"]: row["title"] for row in contact_channels(workspace)}
    channel = data.get("channel")
    if channel not in channels:
        raise ValidationError({"channel": "کانال تماس را از فهرست انتخاب کنید."})
    contact_name = _reason(data, key="contact_name")
    summary = _reason(data, key="summary")
    resolved = data.get("resolved")
    if not isinstance(resolved, bool):
        raise ValidationError({"resolved": "نتیجهٔ تماس (حل شد / حل نشد) را انتخاب کنید."})
    contact_at = _moment(data.get("contact_at"), "contact_at", workspace) if data.get("contact_at") else now
    if contact_at > now:
        raise ValidationError({"contact_at": "زمان تماس نمی‌تواند در آینده باشد."})
    contact = {
        "channel": channel,
        "channel_title": channels[channel],
        "contact_name": contact_name,
        "contact_at": iso(contact_at, workspace),
        "contact_text": fa_moment(contact_at, workspace),
        "summary": summary,
        "resolved": resolved,
        # Ticket 7 (decision 7.10): optionally tell the customer through the portal thread.
        "notified_customer": data.get("notify_customer") is True,
    }
    instance = WorkflowInstance.objects.filter(
        workspace=workspace,
        record_id=issue.id,
        status=WorkflowInstance.Status.RUNNING,
        definition__kind=WorkflowDefinition.Kind.FAST_PATH,
    ).first()
    with transaction.atomic():
        if instance is not None:
            # The ticket runs ticket 4's fast path: the same contact goes through that engine.
            from . import workflow_actions

            if resolved:
                workflow_actions.contact_resolve(
                    workspace,
                    actor,
                    instance.id,
                    {**data, "contact_at": contact["contact_at"], "outcome": "حل شد", "revision": instance.revision},
                    request=request,
                    now=now,
                )
            else:
                workflow_actions.to_standard(
                    workspace, actor, instance.id, {"reason": summary, "revision": instance.revision}, request, now
                )
        elif resolved:
            from plane.db.models import EntityRecord

            subtype = (
                EntityRecord.objects.filter(workspace=workspace, source_id=issue.id).select_related("subtype").first()
            )
            from .workflow_engine import is_fast_path_ticket_type

            support_solved = is_fast_path_ticket_type(subtype.subtype if subtype else None, issue)
            if support_solved:
                from .support_activities import create as create_support_activity

                activity = create_support_activity(
                    workspace,
                    actor,
                    {
                        "customer_id": data.get("customer_id"),
                        "issue_id": str(issue.id),
                        "kind": data.get("activity_kind") or ("phone" if channel == "phone" else "support"),
                        "starts_at": data.get("starts_at"),
                        "ends_at": data.get("ends_at"),
                        "summary": summary,
                        "confirm": data.get("confirm_activity"),
                    },
                    request,
                )
                contact["support_activity_id"] = str(activity.id)
                contact["duration_minutes"] = activity.duration_minutes
        if contact["notified_customer"]:
            from .portal_requests import notify_contact

            notify_contact(issue, actor, contact, request)
        record(issue, actor, "ticket.contact", reason=summary, contact=contact)
        routed = None
        if instance is None:
            if resolved:
                _close_ticket(Issue.objects.select_related("state", "workspace").get(id=issue.id), actor)
            else:
                from .ticket_routing import TicketRoutingService

                routed = TicketRoutingService.route_auto(issue, actor_id=actor.id)
    return {"contact": contact, "routed": routed}


# ---------------------------------------------------------------- ن۱۱ / ۶.۹ history


EVENT_KINDS = {
    "status": ("ticket.category_changed", "record.status_changed", "ticket.status_changed"),
    "assignee": (
        "ticket.referred",
        "ticket.referral_rejected",
        "ticket.referral_accepted",
        "ticket.routed",
        "ticket.queued",
    ),
    "deadline": ("ticket.target_started", "ticket.target_changed", "ticket.target_restarted", "ticket.overdue_flagged"),
    "extension": ("ticket.extension_requested", "ticket.extension_approved", "ticket.extension_rejected"),
    "delay": ("ticket.delay_reported",),
    "contact": ("ticket.contact",),
    "lifecycle": ("ticket.closed", "ticket.reopened"),
    "fields": ("ticket.field_changed", "workflow.field_changed"),
    "work": ("ticket.work_recorded", "ticket.work_corrected", "ticket.work_segment"),
    # Ticket 7: customer portal and quotes on the same ticket history.
    "portal": (
        "portal.request_submitted",
        "portal.customer_message",
        "portal.reply",
        "portal.internal_note",
        "portal.request_approved",
        "portal.request_rejected",
        "portal.info_requested",
        "portal.info_provided",
        "portal.feedback",
        "portal.feedback_edited",
        "quote.created",
        "quote.sent",
        "quote.approved",
        "quote.rejected",
        "quote.revision_requested",
    ),
}


def history(issue, kind=None, *, viewer=None):
    workspace = issue.workspace
    rows = EntityEvent.objects.filter(workspace=workspace, record_id=issue.id).order_by("created_at", "id")
    status_fields = ("ticket_state", "task_status", "status", "state_id")
    if kind:
        if kind not in EVENT_KINDS:
            raise ValidationError({"kind": "نوع رویداد معتبر نیست."})
        matched = Q(event_type__in=EVENT_KINDS[kind])
        # Form saves record one "record.field_changed" row per field; place them under the right filter.
        if kind == "status":
            matched |= Q(event_type="record.field_changed", field__in=status_fields)
        elif kind == "assignee":
            matched |= Q(event_type="record.field_changed", field__in=("ticket_assignees", "assignee"))
        elif kind == "fields":
            matched |= Q(event_type="record.field_changed") & ~Q(
                field__in=(*status_fields, "ticket_assignees", "assignee")
            )
        rows = rows.filter(matched)
    if viewer and rows.filter(event_type="workflow.field_changed").exists():
        from .entity_schema import can_field, role_ids
        from .workflow_engine import entity_fields
        from plane.db.models import EntityRecord

        entity = root_entity(workspace.pk)
        sidecar = EntityRecord.objects.filter(entity=entity, source_id=issue.pk).select_related("subtype").first()
        fields = entity_fields(entity, sidecar.subtype if sidecar else None) if entity else {}
        roles = role_ids(viewer, workspace)
        visible = [code for code, field in fields.items() if not field["config"].get("secret") and can_field(field, roles)]
        rows = rows.exclude(Q(event_type="workflow.field_changed") & ~Q(field__in=visible))
    actors = {u.id: u for u in User.objects.filter(id__in={r.created_by_id for r in rows if r.created_by_id})}
    kinds = {event: name for name, events in EVENT_KINDS.items() for event in events}

    def kind_of(row):
        if row.event_type == "record.field_changed":
            if row.field in status_fields:
                return "status"
            if row.field in ("ticket_assignees", "assignee"):
                return "assignee"
            return "fields"
        return kinds.get(row.event_type, "other")

    from plane.utils.work_statuses import WORK_STATUSES

    labels = {code: title for code, title, _ in WORK_STATUSES}
    if issue.project_id:
        labels.update({str(row.id): row.name for row in State.all_state_objects.filter(project_id=issue.project_id)})

    def status_label(value):
        if isinstance(value, dict):
            value = next(
                (
                    value[key]
                    for key in ("work_status", "ticket_state", "task_status", "state_id", "status")
                    if value.get(key)
                ),
                None,
            )
        if not isinstance(value, str) or not value:
            return None
        return labels.get(value, labels.get(value.lower().replace(" ", "_"), value))

    result = [
        {
            "id": str(row.id),
            "type": row.event_type,
            "kind": kind_of(row),
            "field": row.field,
            "before": row.before,
            "after": row.after,
            "before_label": status_label(row.before) if kind_of(row) == "status" else None,
            "after_label": status_label(row.after) if kind_of(row) == "status" else None,
            "metadata": row.metadata,
            "reason": (row.metadata or {}).get("reason", ""),
            "actor": user_name(actors.get(row.created_by_id)) or "سامانه",
            "created_at": iso(row.created_at, workspace),
            "created_text": fa_moment(row.created_at, workspace),
        }
        for row in rows
    ]
    if not kind and not any(row["type"] == "record.created" for row in result):
        creator = User.objects.filter(id=issue.created_by_id).first()
        result.insert(
            0,
            {
                "id": f"created:{issue.id}",
                "type": "record.created",
                "kind": "other",
                "field": "",
                "before": None,
                "after": None,
                "before_label": None,
                "after_label": None,
                "metadata": {},
                "reason": "",
                "actor": user_name(creator) or "سامانه",
                "created_at": iso(issue.created_at, workspace),
                "created_text": fa_moment(issue.created_at, workspace),
            },
        )
    return result


def deadline_states(issues, workspace, now=None, clocks=None):
    """Classify a page from the same batched working-time projection as its timers."""
    from .ticket_clock import clock_snapshots

    now = now or timezone.now()
    issues = list(issues)
    clocks = clock_snapshots(issues, workspace, now) if clocks is None else clocks
    defaults = {
        row.type_id: row.type.target_minutes for row in issues if row.type_id and "type" in row._state.fields_cache
    }
    missing = {row.type_id for row in issues if row.type_id and row.type_id not in defaults}
    if missing:
        defaults.update(IssueType.objects.filter(id__in=missing).values_list("id", "target_minutes"))
    result = {}
    for issue in issues:
        minutes = issue.target_minutes or defaults.get(issue.type_id)
        if issue.target_started_at and not clock_running(issue):
            result[issue.id] = "closed" if clock_finished(issue) else "paused"
        elif issue.target_date and not minutes:
            result[issue.id] = planned_state(issue, now)
        elif not issue.target_at and not minutes:
            continue
        elif issue.target_anchor_at is None or issue.target_at is None:
            result[issue.id] = "not_started"
        else:
            clock = clocks.get(issue.id, {})
            remaining = clock["seconds"] if clock.get("direction") == -1 else (issue.target_at - now).total_seconds()
            total = (issue.target_calendar or {}).get("total") or 0
            result[issue.id] = (
                "overdue"
                if remaining < 0 or now > issue.target_at
                else "near_due"
                if remaining <= total * 60 * NEAR_DUE_PERCENT / 100
                else "running"
            )
    return result


def _uuid_or_none(value):
    from uuid import UUID

    try:
        return UUID(str(value)) if value else None
    except ValueError:
        return None


def deadline_badges(issue_ids, workspace, now=None, *, rows=None):
    """Compact deadline state for a page of list/kanban rows (bounded by the page size)."""
    now = now or timezone.now()
    rows = (
        list(rows)
        if rows is not None
        else list(
            Issue.objects.filter(id__in=[i for i in issue_ids if i], workspace=workspace)
            .select_related("state", "workspace", "type")
            .defer("description_html", "description_json", "description_binary", "description_stripped")
        )
    )
    from .entity_issue_types import phone_intervals
    from .ticket_clock import clock_snapshots, work_clock

    clocks = clock_snapshots(rows, workspace, now)
    calls = phone_intervals(workspace, [issue.id for issue in rows])
    states = deadline_states(rows, workspace, now, clocks=clocks)
    return {
        str(issue.id): {
            "state": states.get(
                issue.id, "closed" if clock_finished(issue) else "running" if clock_running(issue) else "paused"
            ),
            "clock": clocks.get(issue.id),
            "work_clock": work_clock(issue, clocks.get(issue.id), calls.get(issue.id), now),
            "target_at": iso(planned_end(issue), workspace),
            "target_text": fa_moment(planned_end(issue), workspace),
            "target_minutes": issue.target_minutes or (issue.type.target_minutes if issue.type_id else None),
            "started_at": iso(issue.target_started_at, workspace),
            "clock_target": iso(issue.target_at, workspace) if issue.target_started_at else None,
            "clock_started_at": iso(
                issue.target_started_at + timedelta(seconds=(issue.target_calendar or {}).get("paused_seconds", 0)),
                workspace,
            )
            if issue.target_started_at
            else None,
            "stopped_at": (issue.target_calendar or {}).get("stopped_at") if not clock_running(issue) else None,
        }
        for issue in rows
        if issue.id in states or issue.target_started_at or issue.id in calls or issue.recorded_work
    }


# ---------------------------------------------------------------- ن۱ / ن۱۱ core fields


FIELD_EVENT_TITLES = {
    "priority": "اولویت",
    "target_date": "سررسید",
    "type_id": "نوع",
    "project_id": "پروژه",
    "parent_id": "تیکت والد",
}


def _label(field, value):
    from plane.db.models import Project

    if value in (None, ""):
        return None
    if field == "type_id":
        return IssueType.objects.filter(id=value).values_list("name", flat=True).first() or str(value)
    if field == "project_id":
        return Project.objects.filter(id=value).values_list("name", flat=True).first() or str(value)
    if field == "parent_id":
        return Issue.all_objects.filter(id=value).values_list("name", flat=True).first() or str(value)
    return str(value)


def on_field_changes(issue, changes):
    """One immutable history row per changed core field (any write path)."""
    actor = issue.updated_by_id or issue.created_by_id
    for field, (before, after) in changes.items():
        record(
            issue,
            actor,
            "ticket.field_changed",
            field=field,
            before=_label(field, before),
            after=_label(field, after),
            field_title=FIELD_EVENT_TITLES.get(field, field),
            before_id=str(before) if before else None,
            after_id=str(after) if after else None,
        )


def _ancestors(issue_id, limit=200):
    seen, current = [], issue_id
    while current and len(seen) < limit:
        seen.append(current)
        current = Issue.all_objects.filter(id=current).values_list("parent_id", flat=True).first()
    return seen


def set_parent(workspace, actor, issue_id, data, request=None):
    """Parent/child on Issue.parent: same workspace, visible to the actor, never a cycle."""
    with transaction.atomic():
        visible_ticket(workspace, actor, issue_id, request)
        issue = (
            Issue.objects.select_for_update(of=("self",))
            .select_related("state", "workspace", "project")
            .get(id=issue_id)
        )
        require_owner(issue, actor, request)
        parent_id = data.get("parent_id") or None
        parent = None
        if parent_id:
            try:
                parent = visible_ticket(workspace, actor, parent_id, request)
            except NotFound:
                raise ValidationError({"parent_id": "تیکت والد پیدا نشد یا اجازهٔ دیدن آن را ندارید."})
            if parent.workspace_id != issue.workspace_id:
                raise ValidationError({"parent_id": "تیکت والد باید در همین شرکت باشد."})
            if str(issue.id) in map(str, _ancestors(parent.id)):
                raise ValidationError(
                    {"parent_id": "این انتخاب حلقه می‌سازد؛ تیکت نمی‌تواند والد خودش یا والد والدش باشد."}
                )
        issue.parent = parent
        issue.updated_by = actor
        issue.save()
    return issue


def details_payload(issue, viewer, request=None):
    from .task_visibility import visible_issues

    workspace = issue.workspace
    rows = visible_issues(Issue.objects.filter(workspace=workspace), viewer, workspace.slug, request=request)
    parent = rows.filter(id=issue.parent_id).values("id", "name").first() if issue.parent_id else None
    children = list(rows.filter(parent_id=issue.id).values("id", "name")[:50])
    creator = User.objects.filter(id=issue.created_by_id).first()
    labels = (
        list(issue.labels.filter(label_issue__deleted_at__isnull=True).values_list("name", flat=True))
        if issue.project_id
        else []
    )
    estimate = getattr(issue.estimate_point, "value", None) if issue.estimate_point_id else None
    return {
        "creator": user_name(creator),
        "type": IssueType.objects.filter(id=issue.type_id).values_list("name", flat=True).first()
        if issue.type_id
        else None,
        "project": issue.project.name if issue.project_id else None,
        "priority": issue.priority,
        "due_date": issue.target_date.isoformat() if issue.target_date else None,
        "estimate": estimate,
        "labels": labels,
        "parent": {"id": str(parent["id"]), "name": parent["name"]} if parent else None,
        "parent_hidden": bool(issue.parent_id and not parent),
        "children": [{"id": str(c["id"]), "name": c["name"]} for c in children],
    }


# ---------------------------------------------------------------- ۶.۲ header: status menu and customer


def status_payload(issue, viewer, request=None):
    """Current status and its choices (project states or task-status), each with its ن۶ category.

    Changing it goes through the normal record save (permissions, workflow lock, history);
    ``field`` is the form field bound to the work status.
    """
    from plane.db.models import LookupValue, EntityRecord
    from .entity_schema import schema_fields, can_field, role_ids

    entity = root_entity(issue.workspace_id)
    field = None
    if entity is not None:
        record_row = EntityRecord.objects.filter(entity=entity, source_id=issue.id).select_related("subtype").first()
        _, fields = schema_fields(entity, record_row.subtype if record_row else None)
        field = next((code for code, item in fields.items() if item["binding"].get("source") == "work_status"), None)
    if issue.project_id:
        options = [
            {
                "id": str(row.id),
                "code": row.semantic_code,
                "title": row.name,
                "category": work_category(group=row.group),
            }
            for row in State.objects.filter(project_id=issue.project_id).exclude(group="triage").order_by("sequence")
        ]
        current = str(issue.state_id) if issue.state_id else None
    else:
        options = [
            {"id": row.code, "title": row.title, "category": work_category(status=row.code, project=False)}
            for row in LookupValue.objects.filter(
                category__workspace_id=issue.workspace_id,
                category__code="task-status",
                category__is_active=True,
                is_active=True,
            ).order_by("position", "id")
        ]
        current = issue.status
    can = has_permission(viewer, issue.workspace, "Issue.Status.Edit", request=request) and is_owner(
        issue, viewer, request
    )
    if field:
        can = (
            can
            and can_field(fields[field], role_ids(viewer, issue.workspace), edit=True)
            and not fields[field]["config"].get("readonly")
        )
    from . import workflow_engine as workflow

    instance = workflow.instance_for(entity, issue.pk, active_only=True) if entity else None
    workflow_managed = bool(instance and instance.status == "running")
    referral_routes = []
    if workflow_managed:
        steps = workflow.steps_of(instance.version.graph)
        for edge in workflow.referral_transitions(instance):
            destination = steps[edge["to"]]
            option = next(
                (
                    option
                    for option in options
                    if (option.get("code") if issue.project_id else option["id"]) == destination.get("status_code")
                ),
                None,
            )
            referral_routes.append(
                {
                    "code": edge["code"],
                    "title": edge.get("label") or destination.get("title"),
                    "status": option["id"] if option else None,
                    "status_title": option["title"] if option else "بدون تغییر وضعیت",
                    "reason_required": bool(edge.get("reason_required") or edge.get("kind") in workflow.REASON_KINDS),
                }
            )
        options = [
            option
            for option in options
            if option["id"] == current or (field and workflow.status_input_allowed(instance, field, option["id"]))
        ]
        can = can and any(option["id"] != current for option in options)
    return {
        "field": field,
        "current": current,
        "category": category_of(issue),
        "options": options,
        "can_change": bool(field and can),
        "why": "" if field and can else "اجازهٔ تغییر وضعیت این تیکت را ندارید.",
        "workflow_managed": workflow_managed,
        "hidden_in_form": bool(field and (fields[field]["config"].get("hidden") or fields[field]["hidden_from_form"])),
        "referral_routes": referral_routes,
    }


def customers_of(issue, viewer, request=None):
    """Customer records linked through the existing relation, only those the viewer may see."""
    from plane.db.models import EntityRelationLink
    from .entity_records import record_queryset
    from .customer_directory import customer_entity

    customer = customer_entity(issue.workspace)
    if customer is None:
        return []
    links = EntityRelationLink.objects.filter(relation__deleted_at__isnull=True).filter(
        Q(left_id=issue.id, relation__right_entity=customer) | Q(right_id=issue.id, relation__left_entity=customer)
    )
    ids = {str(link.right_id if str(link.left_id) == str(issue.id) else link.left_id) for link in links}
    if not ids:
        return []
    visible = record_queryset(customer, viewer, request).filter(id__in=ids)
    return [
        {
            "id": str(row.id),
            "title": (row.data or {}).get(customer.title_field) or row.number or "مشتری",
            "entity": customer.code,
        }
        for row in visible[:10]
    ]
