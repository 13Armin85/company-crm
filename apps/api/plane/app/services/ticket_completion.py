"""Validate, record and correct actual completion on a native ticket."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from uuid import uuid4

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from plane.db.models import Issue, ProjectMember, User, WorkspaceMember

from . import ticket_core as core
from .work_calendar import add_available_time, availability, calendar_zone, schedule_for
from .work_time import seconds_in


def _status(issue):
    if issue.project_id:
        from plane.utils.work_statuses import state_status_code

        return state_status_code(issue.state) if issue.state_id else None
    return issue.status


def _performers(issue, actor):
    default = core.primary_assignee(issue)
    members = WorkspaceMember.objects.filter(
        workspace_id=issue.workspace_id, is_active=True, member__is_active=True, member__is_bot=False
    )
    if issue.project_id:
        members = members.filter(member_id__in=ProjectMember.objects.filter(
            project_id=issue.project_id, is_active=True, role__gte=15
        ).values("member_id"))
    if default is None and issue.assignee_id:
        default = issue.assignee
    if default is None:
        default = actor
    if not core.ticket_assigned_to(issue, actor):
        retained = {row["performer_id"] for row in issue.recorded_work.get("rows", [])}
        members = members.filter(member_id__in={str(default.id), *retained})
    people = {str(row.member_id): row.member for row in members.select_related("member")}
    return str(default.id), people


def _capabilities(issue, actor, request, status=None):
    status = status or core.status_payload(issue, actor, request)
    permitted = core.has_permission(actor, issue.workspace, "Issue.Status.Edit", request=request) and core.is_owner(
        issue, actor, request
    )
    if not permitted:
        return "", "شما مجوز تغییر وضعیت این تیکت را ندارید.", False
    if _status(issue) == "closed":
        return "", "این تیکت بسته شده است.", False
    if issue.recorded_work:
        correct = core.ticket_assigned_to(issue, actor) or issue.created_by_id == actor.id
        return "", "انجام کار برای این تیکت قبلاً ثبت شده است.", correct
    if status["category"] == core.DONE:
        return "", "این تیکت در دستهٔ انجام‌شده است.", False
    target = next(
        (row["id"] for row in status["options"] if (row.get("code") or row["id"]) == "done"), ""
    )
    if not target or not status["can_change"]:
        return "", "وضعیت «انجام شده» برای این تیکت قابل انتخاب نیست.", False
    if status["workflow_managed"]:
        from .workflow_actions import ticket_completion_route
        from .workflow_engine import instance_for

        instance = instance_for(core.root_entity(issue.workspace_id), issue.pk, active_only=True)
        if instance:
            try:
                ticket_completion_route(instance, actor, timezone.now())
            except (ValidationError, PermissionDenied) as exc:
                detail = exc.detail
                if isinstance(detail, dict):
                    detail = next(iter(detail.values()))
                if isinstance(detail, list):
                    detail = detail[0]
                return "", str(detail), False
    return target, "", False


def context(issue, actor, request=None, *, status=None, include_performers=True):
    target, why, correct = _capabilities(issue, actor, request, status)
    default, people = _performers(issue, actor) if include_performers and (target or correct) else ("", {})
    return {
        "can_record": bool(target), "can_correct": correct, "why": why, "revision": issue.revision,
        "today": timezone.now().astimezone(calendar_zone(issue.workspace)).date().isoformat(),
        "default_performer": default,
        "performers": [{"id": uid, "name": core.user_name(user)} for uid, user in people.items()],
        "work": issue.recorded_work or None,
    }


def _time(value, *, end=False):
    if end and value == "24:00":
        return time.min, True
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        raise ValueError
    return time.fromisoformat(value), False


def _evaluate(issue, actor, data, now):
    zone = calendar_zone(issue.workspace)
    default, people = _performers(issue, actor)
    raw = data.get("rows")
    if not isinstance(raw, list) or not raw:
        raise ValidationError({"rows": "حداقل یک ردیف زمانی ثبت کنید."})
    rows, errors, intervals, deductions, daily = [], {}, [], {}, defaultdict(int)
    retained = {row["performer_id"]: row for row in issue.recorded_work.get("rows", [])}
    old_segments = {row.get("id") for row in issue.recorded_work.get("rows", [])}
    segments_seen = set()
    for index, row in enumerate(raw):
        key = str(index)
        if not isinstance(row, dict):
            errors[key] = "ردیف زمانی معتبر نیست."
            continue
        try:
            day = date.fromisoformat(row.get("date") or "")
            start_time, _ = _time(row.get("from"))
            end_time, midnight = _time(row.get("to"), end=True)
        except (ValueError, TypeError):
            errors[key] = "تاریخ و ساعت شروع و پایان این ردیف را کامل کنید."
            continue
        if day > now.astimezone(zone).date():
            errors[key] = "تاریخ انجام نمی‌تواند در آینده باشد."
            continue
        starts = datetime.combine(day, start_time, tzinfo=zone)
        ends = datetime.combine(day + timedelta(days=midnight), end_time, tzinfo=zone)
        if ends <= starts:
            errors[key] = "ساعت پایان باید بعد از ساعت شروع باشد."
            continue
        if ends > now:
            errors[key] = "ساعت پایان نمی‌تواند از ساعت فعلی جلوتر باشد."
            continue
        uid = str(row.get("performer_id") or default)
        user = people.get(uid)
        if user is None and uid in retained:
            # A correction can retain a historical performer who left the project.
            user = User.objects.filter(pk=uid).first()
        if user is None:
            errors[key] = "انجام‌دهنده باید از اعضای مجاز تیکت انتخاب شود."
            continue
        note = row.get("note", "")
        if not isinstance(note, str) or len(note) > 2000:
            errors[key] = "توضیح ردیف باید متن و حداکثر ۲۰۰۰ نویسه باشد."
            continue
        segment = row.get("id")
        if segment is not None and (not isinstance(segment, str) or segment not in old_segments or segment in segments_seen):
            errors[key] = "شناسهٔ ردیف اصلاح‌شده معتبر نیست."
            continue
        if segment:
            segments_seen.add(segment)
        intervals.append((starts, ends, index))
        parts = availability(user, starts, ends, issue.workspace)
        schedule = schedule_for(user, day, issue.workspace)
        breaks = [(datetime.combine(day, a, tzinfo=zone), datetime.combine(day, b, tzinfo=zone)) for a, b in schedule.breaks]
        removed = defaultdict(int)
        net = 0
        for part in parts:
            seconds = int((part["end"] - part["start"]).total_seconds())
            if part["available"]:
                net += seconds
            elif part["reason"] == "off_schedule":
                rest = seconds_in(breaks, part["start"], part["end"])
                if rest:
                    removed["break"] += rest
                if seconds > rest:
                    removed["off_schedule" if schedule.working else "holiday"] += seconds - rest
            else:
                removed[part["reason"]] += seconds
        deductions[key] = dict(removed)
        if not net:
            errors[key] = "این بازه کاملاً غیرکاری است و مدت کاری خالص آن صفر است."
        rows.append({
            "index": index, "date": day.isoformat(), "from": row["from"], "to": row["to"],
            "starts_at": starts.isoformat(), "ends_at": ends.isoformat(), "seconds": net,
            "performer_id": uid, "performer": core.user_name(user), "note": note.strip(),
            "id": segment,
        })
        daily[(day, uid)] += net
    active = []
    for starts, ends, index in sorted(intervals):
        active = [(finish, other) for finish, other in active if finish > starts]
        for _, other in active:
            errors[str(index)] = f"این بازه با ردیف {other + 1} هم‌پوشانی دارد."
            errors[str(other)] = f"این بازه با ردیف {index + 1} هم‌پوشانی دارد."
        active.append((ends, index))
    rows.sort(key=lambda row: row["starts_at"])
    starts = min((item[0] for item in intervals), default=None)
    ends = max((item[1] for item in intervals), default=None)
    warnings = []
    for (day, uid), seconds in daily.items():
        performer = people.get(uid) or User.objects.get(pk=uid)
        other = day_totals(issue.workspace, performer, day)
        if daily_warning(issue.workspace, performer, day, seconds + sum(total for iid, total in other.items() if iid != issue.pk)):
            warnings.append({"date": day.isoformat(), "performer": core.user_name(performer)})
    return {
        "rows": rows, "errors": errors, "deductions": deductions,
        "warnings": warnings,
        "seconds": sum(row["seconds"] for row in rows),
        "started_at": starts.isoformat() if starts else None, "ended_at": ends.isoformat() if ends else None,
        "late": bool(starts and starts < issue.created_at), "created_at": issue.created_at.isoformat(),
    }


def _require(issue, actor, request, correct):
    target, why, allowed_correction = _capabilities(issue, actor, request)
    if (correct and not allowed_correction) or (not correct and not target):
        raise PermissionDenied(why if not correct else "اصلاح فقط برای مسئول فعلی یا سازندهٔ مجاز، پیش از بسته‌شدن تیکت ممکن است.")
    return target


def preview(workspace, actor, issue_id, data, request=None, now=None):
    issue = core.visible_ticket(workspace, actor, issue_id, request)
    _require(issue, actor, request, data.get("correct") is True)
    return _evaluate(issue, actor, data, now or timezone.now())


@transaction.atomic
def submit(workspace, actor, issue_id, data, request=None, *, correct=False, now=None):
    from .entity_records import save_record
    from .ticket_clock import clock_snapshots
    from .workflow_actions import complete_ticket_step

    now = now or timezone.now()
    core.lock_ticket(workspace.id, issue_id)
    issue = core.visible_ticket(workspace, actor, issue_id, request)
    Issue.objects.select_for_update().only("id").get(pk=issue_id)
    target = _require(issue, actor, request, correct)
    core.check_ticket_revision(issue, data)
    values = _evaluate(issue, actor, data, now)
    if values["errors"]:
        raise ValidationError({"rows": values["errors"]})
    previous = issue.recorded_work
    status_before = _status(issue)
    late_reason = core._reason(data, "late_reason", values["late"])
    reason = core._reason(data, required=correct)
    note = core._reason(data, "note", False)
    before_clock = clock_snapshots([issue], workspace, now).get(issue.id)
    previous_minutes, _ = core.effective_minutes(issue)
    timer_seconds = None if not before_clock else (
        ((previous_minutes or 0) * 60 - before_clock["seconds"]) if before_clock["direction"] < 0 else before_clock["seconds"]
    )
    workflow_message = previous.get("workflow_message", "")
    if not correct:
        entity = core.root_entity(workspace.id)
        moved, workflow_message = complete_ticket_step(entity, issue, actor, now, reason or late_reason or note)
        if not moved:
            field = core.status_payload(issue, actor, request)["field"]
            save_record(entity, actor, {"revision": issue.revision, "values": {field: target}, "surface": "table"},
                        request=request, identifier=issue.id, include_record=False)
        issue.refresh_from_db()
        if _status(issue) != "done":
            raise ValidationError({"status": "گردش‌کار اجازه نمی‌دهد تیکت در مرحلهٔ «انجام شده» بایستد."})
    starts = datetime.fromisoformat(values["started_at"])
    ends = datetime.fromisoformat(values["ended_at"])
    minutes, _ = core.effective_minutes(issue)
    user_id = values["rows"][0]["performer_id"]
    user = User.objects.get(pk=user_id)
    deadline = add_available_time(user, starts, minutes, workspace) if minutes else None
    late_seconds = max(0, int((ends - deadline).total_seconds())) if deadline else 0
    recorded = {
        **{key: value for key, value in values.items() if key not in {"errors", "deductions", "rows", "warnings"}},
        "rows": [
            {**{key: value for key, value in row.items() if key != "index"}, "id": row["id"] or str(uuid4())}
            for row in values["rows"]
        ],
        "note": note, "late_reason": late_reason, "recorded_at": previous.get("recorded_at", now.isoformat()),
        "recorded_by": previous.get("recorded_by", core.user_name(actor)), "updated_at": now.isoformat(),
        "late_seconds": late_seconds, "workflow_message": workflow_message,
        "previous_timer_seconds": previous.get("previous_timer_seconds") if correct else timer_seconds,
    }
    calendar = {
        **(issue.target_calendar or {}), **core._calendar_info(user, starts, workspace),
        "mode": "working", "stopped_at": ends.isoformat(), "paused_seconds": 0, "total": minutes,
    }
    core._store(
        issue, recorded_work=recorded, target_started_at=starts, target_anchor_at=None,
        target_anchor_minutes=minutes - recorded["seconds"] // 60 if minutes else None,
        target_at=deadline, target_calendar=calendar,
    )
    core.advance_ticket_revision(issue)
    core.record(
        issue, actor, "ticket.work_corrected" if correct else "ticket.work_recorded",
        before=previous or {"status": status_before, "clock": before_clock},
        after={**recorded, "status": _status(issue)}, reason=reason or late_reason,
    )
    former_rows = {row.get("id"): row for row in previous.get("rows", [])}
    for row in recorded["rows"]:
        before = former_rows.pop(row["id"], None)
        if before == row:
            continue
        core.record(
            issue, actor, "ticket.work_segment", before=before,
            after=row, reason=reason, recorded_by=core.user_name(actor),
        )
    for before in former_rows.values():
        core.record(issue, actor, "ticket.work_segment", before=before, after=None, reason=reason)
    return {"revision": issue.revision, "work": recorded}


def day_totals(workspace, user, day, issues=None):
    day_key, uid = day.isoformat(), str(user.id)
    lookup = {"rows": [{"date": day_key, "performer_id": uid}]}
    rows = Issue.objects.filter(workspace=workspace, recorded_work__contains=lookup)
    if issues is not None:
        rows = rows.filter(id__in=issues)
    return {
        issue_id: sum(row["seconds"] for row in work["rows"] if row["date"] == day_key and row["performer_id"] == uid)
        for issue_id, work in rows.values_list("id", "recorded_work")
    }


def daily_warning(workspace, user, day, seconds):
    zone = calendar_zone(workspace)
    start = datetime.combine(day, time.min, tzinfo=zone)
    end = start + timedelta(days=1)
    windows = schedule_for(user, day, workspace).intervals(zone)
    return seconds > seconds_in(windows, start, end)
