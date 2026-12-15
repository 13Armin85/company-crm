"""Keep a concrete workflow recipient and the native ticket assignment consistent."""

from django.db.models import F

from plane.db.models import EntityRecord, Issue, IssueAssignee


def synchronize_ticket_assignee(instance, step, resolved, actor, now, *, explicit=False):
    user = resolved.get("assignee")
    if instance.entity.adapter != "ticket" or user is None or resolved.get("error"):
        return False
    # A subject-owned start is the sender's drafting step, not an instruction
    # to replace the recipient selected (or defaulted) in the published form.
    if not explicit and step.get("type") == "start" and (step.get("assignee") or {}).get("type") == "subject":
        return False
    from .production_deadline import require_production_deadline
    from .ticket_core import _check_project_member, _replace_assignee, _retarget, _store, effective_minutes, record, user_name

    issue = Issue.objects.select_for_update(of=("self",)).select_related("workspace", "type").get(
        pk=instance.record_id, workspace=instance.workspace,
    )
    _check_project_member(issue, user)
    minutes, _ = effective_minutes(issue)
    step_minutes = step.get("target_minutes") or instance.target_minutes
    require_production_deadline(instance.workspace, [user.id], minutes=minutes or step_minutes, due_date=issue.target_date)
    previous = set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True))
    changed = previous != {user.id}
    if changed:
        _replace_assignee(issue, user)
        EntityRecord.objects.filter(entity=instance.entity, source_id=issue.pk).update(
            revision=F("revision") + 1, updated_at=now,
        )
        record(
            issue, actor, "ticket.referred", field="assignee",
            before=sorted(map(str, previous)), after=[str(user.id)],
            reason=resolved.get("reason", ""), to_name=user_name(user),
            workflow_instance=str(instance.pk), workflow_step=step.get("code"),
        )
    if not minutes and step_minutes:
        _store(issue, target_minutes=step_minutes, target_calendar={**(issue.target_calendar or {}), "mode": "elapsed"})
        _retarget(issue, minutes, step_minutes, "workflow", now)
        record(issue, actor, "ticket.target_changed", field="target_minutes", before=minutes, after=step_minutes,
               workflow_instance=str(instance.pk), workflow_step=step.get("code"))
    return changed or bool(not minutes and step_minutes)
