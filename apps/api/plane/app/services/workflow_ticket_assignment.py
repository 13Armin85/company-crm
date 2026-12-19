"""Keep a concrete workflow recipient and the native ticket assignment consistent."""

from django.db.models import F

from plane.db.models import EntityRecord, Issue, IssueAssignee, User, WorkspaceMember, ProjectMember, TicketRoleQueueEntry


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
    from .organizational_tasks import can_manage_ticket

    # The organization already authorizes upstream managers to this particular
    # ticket. A published workflow must be able to assign it to that manager
    # without granting membership or access to the project's other records.
    managers = {person.pk for person in users if issue.project_id and can_manage_ticket(person, issue)}
    predetermined = (
        (not explicit or resolved.get("configured_recipient") is True)
        and (step.get('assignee') or {}).get('type') in {'user','role','direct_manager','upper_manager','record_field','subject'}
        and instance.version.definition_id == instance.definition_id
        and instance.version.status in {'published','retired'}
        and instance.definition.workspace_id == issue.workspace_id
    )
    if predetermined:
        active = set(WorkspaceMember.objects.filter(workspace_id=issue.workspace_id,member_id__in=[person.pk for person in users],is_active=True,member__is_active=True).values_list('member_id',flat=True))
        if any(person.pk not in active for person in users):
            from rest_framework.exceptions import ValidationError
            raise ValidationError('مسئول گردش کار باید عضو فعال همین شرکت باشد.')
    if user is None and issue.project_id and not predetermined:
        allowed = set(
            ProjectMember.objects.filter(project_id=issue.project_id, is_active=True).values_list(
                "member_id", flat=True
            )
        )
        users = [person for person in users if person.pk in allowed or person.pk in managers]
        if not users:
            from rest_framework.exceptions import ValidationError

            raise ValidationError("هیچ‌یک از مسئولان این نقش عضو پروژهٔ تیکت نیستند؛ اعضای پروژه و نقش را بررسی کنید.")
    for person in users:
        if person.pk not in managers and not predetermined:
            _check_project_member(issue, person)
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
        EntityRecord.objects.filter(entity=instance.entity, source_id=issue.pk).update(
            revision=F("revision") + 1,
            updated_at=now,
        )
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
