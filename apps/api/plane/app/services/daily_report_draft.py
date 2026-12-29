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
    SupportActivity,
    WorkEvent,
)
from .report_scope import visible_ticket_ids
from .entity_records import permission, record_queryset
from .ticket_core import CATEGORY_TITLES, DONE, category_of
from .work_calendar import calendar_zone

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


def suggestions(workspace, user, day, request=None, now=None, *, include_unmeasured=False):
    now = now or timezone.now()
    start, end = _bounds(day, workspace)
    end = min(end, now)
    zone = calendar_zone(workspace)
    from .ticket_work_sessions import day_seconds
    from .ticket_completion import day_totals

    worked = day_seconds(workspace, user, day, now=now)
    actions = {key: {"phrases": [], "at": end} for key, seconds in worked.items() if seconds > 0}
    # A completion on the selected day is relevant even without a provable timer.
    completed = EntityEvent.objects.filter(
        workspace=workspace, event_type="ticket.category_changed", metadata__category_after=DONE,
        created_at__gte=start, created_at__lt=end,
    ).filter(Q(record_id__in=Issue.objects.filter(workspace=workspace).filter(Q(issue_assignee__assignee=user) | Q(assignee=user)).values("id")) | Q(record_id__in=worked))
    completed = completed.exclude(record_id__in=Issue.objects.filter(workspace=workspace).exclude(recorded_work={}).values("id"))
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
    phone_records = EntityRecord.objects.filter(
        workspace=workspace,
        entity__code="ticket",
        subtype__code__in=("ticket-phone", "phone-call"),
        data__ticket_phone_date=day.isoformat(),
    ).filter(
        Q(created_by=user)
        | Q(
            source_id__in=Issue.objects.filter(
                workspace=workspace,
                issue_assignee__assignee=user,
            ).values("id")
        )
    )
    for row in phone_records.only("source_id", "data", "created_at"):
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
        ).only("source_id", "number", "data")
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
    manual = day_totals(workspace, user, day, issues)
    for issue_id, entry in actions.items():
        issue = issues.get(issue_id)
        if issue is None:
            continue  # no access any more (or not a ticket): never suggested
        number = numbers.get(issue.id) or f"#{issue.sequence_id}"
        category = DONE if issue.id in manual else historical.get(issue.id) or future_before.get(issue.id) or category_of(issue)
        description = (issue.description_stripped or "").strip()
        # Describe the actual ticket; internal operations never become report text.
        summary = f"{number} «{issue.name}»"
        if description:
            summary += f" — {description[:1200]}"
        interval = {}
        record = records.get(issue_id)
        if record and record.data.get("ticket_phone_date") and issue.id not in manual:
            from .entity_issue_types import report_phone_interval

            if record.data["ticket_phone_date"] != day.isoformat():
                continue
            interval = report_phone_interval(record.data, workspace, day)
            if not interval:
                continue
            if interval and datetime.fromisoformat(interval["ends_at"]) > now:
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
                "worked_seconds": int(
                    (
                        datetime.fromisoformat(interval["ends_at"]) - datetime.fromisoformat(interval["starts_at"])
                    ).total_seconds()
                )
                if interval
                else worked.get(issue.id, 0),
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
                    "text": f"{text} — {activity.get_kind_display()} از ساعت {activity.starts_at.astimezone(zone):%H:%M} تا {activity.ends_at.astimezone(zone):%H:%M}",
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
