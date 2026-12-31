"""Traceable suggestions from actual ticket work intervals, saved phone calls and
confirmed calendar/support events. Server-side current visibility is checked before
including a source. Audit operations, comments and workflow decisions are never work
report entries. Suggestions are persisted only when the person saves the report.
"""

from datetime import datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from plane.db.models import (
    ActivityConfirmation,
    EntityRecord,
    EntityEvent,
    Issue,
    IssueActivity,
    SupportActivity,
    TicketWorkSession,
    WorkEvent,
)
from .report_scope import visible_ticket_ids
from .entity_records import permission, record_queryset
from .ticket_core import CATEGORY_TITLES, DONE, category_of
from .work_calendar import calendar_zone
from .entity_issue_types import PHONE_TICKET_CODES, phone_records, report_phone_interval

EVENT_TEMPLATES = {
    "meeting": "شرکت در جلسهٔ «{title}»",
    "mission": "انجام مأموریت «{title}»",
    "event": "شرکت در رویداد «{title}»",
}


def _bounds(day, workspace):
    zone = calendar_zone(workspace)
    start = datetime.combine(day, time(0), tzinfo=zone)
    return start, start + timedelta(days=1)


def _add(actions, issue_id, phrase, at):
    entry = actions.setdefault(issue_id, {"phrases": [], "at": at})
    if phrase not in entry["phrases"]:
        entry["phrases"].append(phrase)
    entry["at"] = max(entry["at"], at)


def _day_activity(workspace, user, start, end, worked):
    """An old running timer alone does not prove activity on another day."""
    actions = {}
    timed = TicketWorkSession.objects.filter(workspace=workspace, user=user, issue__recorded_work={}).filter(
        Q(starts_at__gte=start, starts_at__lt=end) | Q(ends_at__gte=start, ends_at__lt=end)
    )
    for row in timed.only("issue_id", "starts_at", "ends_at"):
        moment = row.ends_at if row.ends_at and start <= row.ends_at < end else row.starts_at
        _add(actions, row.issue_id, "", moment)
    # Legacy intervals have no session rows; only their actual start/resume day
    # is evidence. Keep the clock ledger and its duration calculations intact.
    for row in Issue.objects.filter(workspace=workspace, id__in=worked, recorded_work={}).only(
        "id", "target_started_at", "target_anchor_at"
    ):
        for moment in (row.target_started_at, row.target_anchor_at):
            if moment and start <= moment < end:
                _add(actions, row.id, "", moment)
    native_ids = Issue.objects.filter(workspace=workspace, recorded_work={}).values("id")
    changes = EntityEvent.objects.filter(
        workspace=workspace, created_by=user, record_id__in=native_ids,
        created_at__gte=start, created_at__lt=end,
        event_type__in=("ticket.category_changed", "ticket.status_changed", "record.status_changed",
                        "ticket.field_changed", "record.field_changed", "workflow.field_changed"),
    )
    for row in changes.only("record_id", "created_at"):
        _add(actions, row.record_id, "", row.created_at)
    # Project-native edits can arrive through IssueActivity rather than the
    # entity adapter. Never turn comment/audit text into a report entry.
    changes = IssueActivity.objects.filter(
        workspace=workspace, actor=user, issue_id__in=native_ids,
        created_at__gte=start, created_at__lt=end,
        field__in=("state", "status", "name", "description", "priority", "start_date", "target_date", "assignees"),
    )
    for row in changes.only("issue_id", "created_at"):
        _add(actions, row.issue_id, "", row.created_at)
    return actions


def suggestions(workspace, user, day, request=None, now=None, *, include_unmeasured=False):
    now = now or timezone.now()
    start, end = _bounds(day, workspace)
    end = min(end, now)
    zone = calendar_zone(workspace)
    from .ticket_work_sessions import day_seconds
    from .ticket_completion import day_totals

    worked = day_seconds(workspace, user, day, now=now)
    activity = _day_activity(workspace, user, start, end, worked)
    manual = day_totals(workspace, user, day, worked)
    worked = {key: seconds for key, seconds in worked.items() if key in activity or key in manual}
    actions = {
        key: activity.get(key, {"phrases": [], "at": end - timedelta(microseconds=1)})
        for key, seconds in worked.items() if seconds > 0
    }
    if include_unmeasured:
        for key, entry in activity.items():
            actions.setdefault(key, entry)
    # A completion on the selected day is relevant even without a provable timer.
    completed = EntityEvent.objects.filter(
        workspace=workspace, event_type="ticket.category_changed", metadata__category_after=DONE,
        created_at__gte=start, created_at__lt=end,
    ).filter(Q(record_id__in=Issue.objects.filter(workspace=workspace).filter(
        Q(issue_assignee__assignee=user) | Q(assignee=user)
    ).values("id")) | Q(record_id__in=worked))
    completed = completed.exclude(
        record_id__in=Issue.objects.filter(workspace=workspace).exclude(recorded_work={}).values("id")
    )
    for event in completed.only("record_id", "created_at"):
        actions.setdefault(event.record_id, {"phrases": [], "at": event.created_at})
    issues = {
        row.id: row
        for row in Issue.objects.filter(workspace=workspace, id__in=actions)
        .filter(id__in=visible_ticket_ids(user, workspace, request))
        .select_related("state", "project", "workspace")
    }
    # Phone work belongs to the actual call date, even if entered on another day.
    # Keep the query bounded by date/actor and apply current ticket visibility below.
    calls = phone_records(workspace, day).filter(
        Q(created_by=user)
        | Q(
            source_id__in=Issue.objects.filter(
                workspace=workspace,
                issue_assignee__assignee=user,
            ).values("id")
        )
    )
    intervals = {}
    for row in calls.only("source_id", "data", "created_at"):
        interval = report_phone_interval(row.data, workspace, day)
        if interval and datetime.fromisoformat(interval["ends_at"]) <= now:
            intervals[row.source_id] = interval
            _add(actions, row.source_id, "", row.created_at)
    missing_ids = set(actions) - set(issues)
    if missing_ids:
        issues.update(
            {
                row.id: row
                for row in Issue.objects.filter(
                    workspace=workspace,
                    id__in=missing_ids,
                )
                .filter(id__in=visible_ticket_ids(user, workspace, request))
                .select_related("state", "project", "workspace")
            }
        )
    records = {
        row.source_id: row
        for row in EntityRecord.objects.filter(
            workspace=workspace,
            source_id__in=issues,
            entity__code="ticket",
        ).only("source_id", "number", "subtype__code").select_related("subtype")
    }
    numbers = {key: row.number for key, row in records.items()}
    historical = {}
    future_before = {}
    for event in EntityEvent.objects.filter(
        workspace=workspace, record_id__in=issues, event_type="ticket.category_changed",
    ).order_by("created_at", "id").only("record_id", "created_at", "metadata"):
        if event.created_at < end:
            historical[event.record_id] = event.metadata.get("category_after")
        elif event.record_id not in future_before:
            future_before[event.record_id] = event.metadata.get("category_before")
    result = []
    for issue_id, entry in actions.items():
        issue = issues.get(issue_id)
        if issue is None:
            continue  # no access any more (or not a ticket): never suggested
        number = numbers.get(issue.id) or f"#{issue.sequence_id}"
        category = (DONE if issue.id in manual else historical.get(issue.id)
                    or future_before.get(issue.id) or category_of(issue))
        description = (issue.description_stripped or "").strip()
        # Describe the actual ticket; internal operations never become report text.
        summary = f"{number} «{issue.name}»"
        if description:
            summary += f" — {description[:1200]}"
        interval = intervals.get(issue_id, {})
        record = records.get(issue_id)
        if not interval and record and record.subtype and record.subtype.code in PHONE_TICKET_CODES:
            continue
        result.append(
            {
                "key": f"issue:{issue.id}",
                "kind": "phone" if interval else "done" if category == DONE else "in_progress",
                "text": summary,
                "source_kind": "issue",
                "source_id": str(issue.id),
                "source_label": f"تیکت {number} — وضعیت در روز انتخاب‌شده: {CATEGORY_TITLES[category]}",
                "unmeasured": not interval and not worked.get(issue.id, 0),
                "issue": {"id": str(issue.id), "number": number, "title": issue.name},
                "link": f"/edit/ticket/{issue.id}",
                "at": interval.get("ends_at") or entry["at"].astimezone(zone).isoformat(),
                "worked_seconds": worked.get(issue.id, 0),
                "time_source": "phone" if interval else "recorded" if issue.id in manual else "timer",
                **interval,
            }
        )
    # Ticket creation is an explicit separate report entry, without timer duration.
    created = list(Issue.objects.filter(
        workspace=workspace, created_by=user, is_draft=False, created_at__gte=start, created_at__lt=end,
        id__in=visible_ticket_ids(user, workspace, request),
    ).only("id", "name", "created_at").order_by("created_at", "id"))
    created_numbers = dict(EntityRecord.objects.filter(
        workspace=workspace, entity__code="ticket", source_id__in=[issue.id for issue in created],
    ).values_list("source_id", "number"))
    for issue in created:
        number = created_numbers.get(issue.id) or str(issue.id)
        result.append({
            "key": f"creation:{issue.id}", "kind": "created", "text": f"ساخت تیکت {number} «{issue.name}»",
            "source_kind": "creation", "source_id": str(issue.id), "source_label": "تیکت ساخته‌شده در روز انتخاب‌شده",
            "issue": {"id": str(issue.id), "number": number, "title": issue.name},
            "link": f"/edit/ticket/{issue.id}", "at": issue.created_at.astimezone(zone).isoformat(),
            "worked_seconds": None, "time_source": "",
        })
    # 6. Only past events explicitly confirmed as done by this person.
    events = list(
        WorkEvent.objects.filter(
            workspace=workspace,
            deleted_at__isnull=True,
            participant_rows__user=user,
            participant_rows__deleted_at__isnull=True,
            starts_at__lt=_bounds(day, workspace)[1],
            ends_at__gt=start,
            ends_at__lte=now,
        )
        .exclude(status=WorkEvent.Status.CANCELLED)
        .distinct()
        .order_by("starts_at")
    )
    outcomes = {
        row.source_id: row.outcome
        for row in ActivityConfirmation.objects.filter(
            workspace=workspace,
            user=user,
            source_type="event",
            source_id__in=[e.id for e in events],
            deleted_at__isnull=True,
        )
    }
    for event in events:
        if outcomes.get(event.id) != ActivityConfirmation.Outcome.DONE:
            continue
        result.append(
            {
                "key": f"event:{event.id}",
                "kind": "done",
                "text": " — ".join(
                    part
                    for part in (EVENT_TEMPLATES[event.kind].format(title=event.title), event.description.strip())
                    if part
                ),
                "source_kind": "event",
                "source_id": str(event.id),
                "source_label": f"{event.get_kind_display()} تقویم — تأییدشده توسط شما",
                "issue": None,
                "link": "/calendar",
                "at": event.ends_at.astimezone(zone).isoformat(),
                "worked_seconds": max(0, int((min(event.ends_at, end) - max(event.starts_at, start)).total_seconds())),
                "time_source": "event",
                "starts_at": event.starts_at.astimezone(zone).isoformat(),
                "ends_at": event.ends_at.astimezone(zone).isoformat(),
            }
        )
    # 7. Confirmed support intervals are suggested from their own record.
    from .customer_directory import customer_entity as find_customer_entity

    activity_rows = SupportActivity.objects.filter(
        workspace=workspace,
        supporter=user,
        issue__isnull=False,
        starts_at__gte=start,
        starts_at__lt=_bounds(day, workspace)[1],
        ends_at__lte=now,
        confirmed_at__isnull=False,
    )
    customer_entity = find_customer_entity(workspace) if activity_rows.exists() else None
    if customer_entity and permission(customer_entity, user, "view", request):
        visible_customers = record_queryset(customer_entity, user, request).values("id")
        activities = activity_rows.filter(
            customer_id__in=visible_customers,
            issue_id__in=visible_ticket_ids(user, workspace, request),
        ).select_related("customer", "issue")
        activity_issues = set()
        for activity in activities:
            activity_issues.add(str(activity.issue_id))
            title = (activity.customer.data or {}).get(customer_entity.title_field) or activity.customer.number
            text = activity.summary or (activity.issue.name if activity.issue_id else f"رسیدگی به مشتری «{title}»")
            result.append(
                {
                    "key": f"activity:{activity.id}",
                    "kind": "done",
                    "text": (f"{text} — {activity.get_kind_display()} از ساعت "
                             f"{activity.starts_at.astimezone(zone):%H:%M} تا "
                             f"{activity.ends_at.astimezone(zone):%H:%M}"),
                    "source_kind": "activity",
                    "source_id": str(activity.id),
                    "source_label": f"{activity.get_kind_display()} برای «{title}» — زمان تأییدشده",
                    "issue": (
                        {
                            "id": str(activity.issue_id),
                            "number": numbers.get(activity.issue_id) or "",
                            "title": activity.issue.name,
                        }
                        if activity.issue_id
                        else None
                    ),
                    "link": (
                        f"/edit/ticket/{activity.issue_id}"
                        if activity.issue_id
                        else f"/entities/{customer_entity.code}/{activity.customer_id}"
                    ),
                    "at": activity.ends_at.astimezone(zone).isoformat(),
                    "worked_seconds": int((activity.ends_at - activity.starts_at).total_seconds()),
                    "time_source": "activity",
                    "starts_at": activity.starts_at.astimezone(zone).isoformat(),
                    "ends_at": activity.ends_at.astimezone(zone).isoformat(),
                }
            )
        # A confirmed ticket interval supersedes its generic ticket suggestion.
        result = [row for row in result if row["source_kind"] != "issue" or row["source_id"] not in activity_issues]
    result.sort(key=lambda row: row["at"])
    return result
