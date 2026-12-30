"""Keep a concrete workflow recipient and the native ticket assignment consistent."""

from plane.db.models import Issue, IssueAssignee, User, TicketRoleQueueEntry
from .entity_issue_types import SUPPORT_TICKET_CODE


def initial_support_recipient(instance, step, resolved):
    rule = step.get("assignee") or {}
    if (
        instance.entity.adapter != "ticket"
        or getattr(instance.definition.subtype, "code", None) != SUPPORT_TICKET_CODE
        or step.get("type") != "start"
        or rule.get("type") != "record_field"
        or rule.get("field") != "__record_creator"
    ):
        return resolved
    selected = (
        IssueAssignee.objects.filter(issue_id=instance.record_id, assignee__is_active=True)
        .select_related("assignee").order_by("created_at", "id").first()
    )
    if selected:
        return {**resolved, "assignee": selected.assignee, "candidates": [], "error": None, "reason": "گیرندهٔ تیکت"}
    return resolved


def synchronize_ticket_assignee(instance, step, resolved, actor, now, *, explicit=False):
    user = resolved.get("assignee")
    if (
        instance.entity.adapter != "ticket"
        or resolved.get("error")
        or (user is None and not resolved.get("candidates"))
    ):
        return False
    # A subject-owned start is the sender's drafting step, not an instruction
    # to replace the recipient selected (or defaulted) in the published form.
    if not explicit and step.get("type") == "start" and (step.get("assignee") or {}).get("type") == "subject":
        return False
    from .production_deadline import require_production_deadline
    from .ticket_core import (
        _check_project_member,
        _replace_assignee,
        _retarget,
        _store,
        effective_minutes,
        record,
        user_name,
    )

    from .ticket_core import lock_ticket

    lock_ticket(instance.workspace_id, instance.record_id)
    issue = (
        Issue.objects.select_for_update(of=("self",))
        .select_related("workspace", "type")
        .get(
            pk=instance.record_id,
            workspace=instance.workspace,
        )
    )
    users = (
        [user]
        if user is not None
        else list(User.objects.filter(pk__in=resolved["candidates"], is_active=True).order_by("id"))
    )
    from rest_framework.exceptions import ValidationError

    for person in users:
        try:
            _check_project_member(issue, person)
        except ValidationError as exc:
            raise ValidationError({"workflow_recipient": exc.detail}) from exc
    if user is None:
        resolved["candidates"] = [str(person.pk) for person in users]
        if len(users) == 1:
            user = users[0]
            resolved["assignee"], resolved["candidates"] = user, []
    minutes, _ = effective_minutes(issue)
    step_minutes = step.get("target_minutes") or instance.target_minutes
    require_production_deadline(
        instance.workspace, [person.pk for person in users], minutes=minutes or step_minutes, due_date=issue.target_date
    )
    previous = set(IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True))
    current = {person.pk for person in users}
    changed = previous != current
    if changed:
        if user is not None:
            _replace_assignee(issue, user)
        else:
            for assignment in IssueAssignee.objects.filter(issue=issue).exclude(assignee_id__in=current):
                assignment.delete()
            for person in users:
                IssueAssignee.objects.get_or_create(
                    issue=issue,
                    assignee=person,
                    deleted_at__isnull=True,
                    defaults={"workspace_id": issue.workspace_id, "project_id": issue.project_id},
                )
            if not issue.project_id:
                Issue.objects.filter(pk=issue.pk).update(assignee=users[0])
            TicketRoleQueueEntry.objects.filter(issue=issue, status="open").update(status="closed")
        from .ticket_core import sync_ticket_revision

        issue.refresh_from_db()
        sync_ticket_revision(issue)
        if not resolved.get("native_referral"):
            record(
                issue,
                actor,
                "ticket.referred",
                field="assignee",
                before=sorted(map(str, previous)),
                after=sorted(map(str, current)),
                reason=resolved.get("reason", ""),
                to_name="، ".join(user_name(person) for person in users),
                workflow_instance=str(instance.pk),
                workflow_step=step.get("code"),
            )
    if not minutes and step_minutes:
        _store(issue, target_minutes=step_minutes, target_calendar={**(issue.target_calendar or {}), "mode": "elapsed"})
        _retarget(issue, minutes, step_minutes, "workflow", now)
        record(
            issue,
            actor,
            "ticket.target_changed",
            field="target_minutes",
            before=minutes,
            after=step_minutes,
            workflow_instance=str(instance.pk),
            workflow_step=step.get("code"),
        )
    return changed or bool(not minutes and step_minutes)
