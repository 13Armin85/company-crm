"""Ticket 5: one hook for every status write path (API, entity engine, workflow, admin).

Bulk ``QuerySet.update`` calls bypass it by design of Django; ticket status writes in
this codebase go through ``save()``.
"""

from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from plane.db.models import Issue, State, WorkspaceTask


def _old_category(instance):
    from plane.app.services.ticket_core import work_category

    original = getattr(instance, "_original_values", {})
    if instance.project_id:
        state_id = original.get("state_id")
        group = (
            State.all_state_objects.filter(id=state_id).values_list("group", flat=True).first() if state_id else None
        )
        return work_category(group=group)
    return work_category(status=original.get("status"), project=False)


HISTORY_FIELDS = ("priority", "target_date", "type_id", "project_id", "parent_id")


@receiver(pre_save, sender=Issue)
@receiver(pre_save, sender=WorkspaceTask)
def remember_category(sender, instance, raw=False, **kwargs):
    if raw:
        return
    instance._t5_changes = (
        {}
        if instance._state.adding
        else {
            field: (instance._original_values.get(field), getattr(instance, field))
            for field in HISTORY_FIELDS
            if instance.has_changed(field)
        }
    )
    if instance._state.adding:
        instance._t5_old = None
        return
    if not (instance.has_changed("state_id") or instance.has_changed("status")):
        instance._t5_old = "unchanged"
        return
    instance._t5_old = _old_category(instance)


@receiver(post_save, sender=Issue)
@receiver(post_save, sender=WorkspaceTask)
def apply_ticket_lifecycle(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    from plane.app.services.ticket_core import on_field_changes, on_saved, sync_ticket_revision, record

    changes = getattr(instance, "_t5_changes", {})
    if changes and not created:
        on_field_changes(instance, changes)
    old = getattr(instance, "_t5_old", "unchanged")
    if old != "unchanged":
        on_saved(instance, old, created)
    from plane.app.services.ticket_work_sessions import reconcile

    reconcile(
        instance, activate=created or old != "unchanged" or "assignee_id" in getattr(instance, "_revision_changes", {})
    )
    sync_ticket_revision(instance)
    native_status = "state_id" if instance.project_id else "status"
    delta = getattr(instance, "_revision_changes", {}).get(native_status)
    if delta:
        from plane.app.services.ticket_batch_context import ticket_write_metadata

        metadata = ticket_write_metadata.get() or {}
        record(
            instance,
            instance.updated_by_id or instance.created_by_id,
            "ticket.status_changed",
            field=native_status,
            before=delta[0],
            after=delta[1],
            reason=metadata.get("reason", "تغییر وضعیت تیکت"),
        )
    for field in ("state_id", "status", *HISTORY_FIELDS):
        instance._original_values[field] = getattr(instance, field)
    instance._t5_changes = {}


from django.db.models.signals import post_delete
from plane.db.models import IssueAssignee


@receiver(post_save, sender=IssueAssignee)
@receiver(post_delete, sender=IssueAssignee)
def reconcile_assignment_sessions(sender, instance, raw=False, created=False, **kwargs):
    if raw:
        return
    from plane.app.services.ticket_work_sessions import reconcile

    if Issue.objects.filter(pk=instance.issue_id).exists():
        from plane.app.services.ticket_core import advance_ticket_revision

        issue = instance.issue
        if getattr(instance, "_assignment_changed", True):
            advance_ticket_revision(issue)
        reconcile(issue, activate=created)
