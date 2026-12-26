"""Refresh affected budgets when availability changes; no polling or per-second writes."""

from django.db import transaction
from django.db.models.signals import post_save, post_delete
from django.dispatch import receiver
from plane.db.models import UserAbsence, WorkEvent, WorkEventParticipant, WorkHoliday, IssueComment


@receiver(post_save, sender=UserAbsence)
@receiver(post_delete, sender=UserAbsence)
@receiver(post_save, sender=WorkEvent)
@receiver(post_delete, sender=WorkEvent)
@receiver(post_save, sender=WorkEventParticipant)
@receiver(post_delete, sender=WorkEventParticipant)
@receiver(post_save, sender=WorkHoliday)
@receiver(post_delete, sender=WorkHoliday)
def availability_changed(sender, instance, raw=False, **kwargs):
    if raw:
        return
    from plane.app.services.ticket_clock import refresh_deadlines
    from plane.db.models import Workspace

    workspace_id = instance.event.workspace_id if sender == WorkEventParticipant else instance.workspace_id
    user_ids = [instance.user_id] if sender in {UserAbsence, WorkEventParticipant} else None

    def refresh():
        workspace = Workspace.objects.filter(pk=workspace_id).first()
        if workspace:
            refresh_deadlines(workspace, user_ids)

    transaction.on_commit(refresh)


@receiver(post_save, sender=IssueComment)
def notify_ticket_creator(sender, instance, created, raw=False, **kwargs):
    if raw or not created or not instance.issue_id:
        return
    issue = instance.issue
    actor_id = instance.actor_id or instance.created_by_id
    if instance.access != "INTERNAL" and (not issue.created_by_id or issue.created_by_id == actor_id):
        return

    # No note/correspondence body is copied, including internal notes.
    def notify():
        from plane.app.services.crm_notifications import notify_members
        from plane.db.models import WorkspaceMember

        internal = instance.access == "INTERNAL"
        # notify_members rechecks each receiver's current ticket/project access.
        receivers = WorkspaceMember.objects.filter(workspace_id=issue.workspace_id, is_active=True).values_list("member_id", flat=True) if internal else [issue.created_by_id]

        notify_members(
            issue.workspace_id,
            receivers,
            actor_id=actor_id,
            sender="crm:ticket:comment",
            entity_name="issue",
            entity_id=issue.id,
            project_id=issue.project_id,
            title=f"یادداشت جدید برای تیکت «{issue.name[:180]}»" if internal else "یادداشت یا مکاتبهٔ جدید در تیکت شما",
            data={"crm_event": {"kind": "comment", "path": f"/edit/ticket/{issue.id}?tab=notes"}, "comment_id": str(instance.id)},
            include_actor=internal,
        )

    transaction.on_commit(notify)
