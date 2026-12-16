"""Ordered current work recipients shared by table serializers and exports.

This is a read projection: it never changes the recipient input's cardinality,
assignment permissions, referral rules or workflow ownership.
"""

from plane.db.models import IssueAssignee


def recipient_source(entity, field):
    from .entity_schema import is_ticket_recipient_alias

    source = field.get("binding", {}).get("source")
    return bool(
        entity.adapter in {"ticket", "task"}
        and field.get("kind") == "user"
        and (source in {"assignee_id", "assignee_ids"} or is_ticket_recipient_alias(entity, field))
    )


def presentation_source(entity, field):
    return "work_recipients" if recipient_source(entity, field) else field.get("binding", {}).get("source")


def prefetch_recipients(items):
    missing = {item.pk: item for item in items if not hasattr(item, "current_assignments")}
    if not missing:
        return
    for item in missing.values():
        item.current_assignments = []
    for assignment in (
        IssueAssignee.objects.filter(issue_id__in=missing)
        .select_related("assignee__avatar_asset")
        .order_by("created_at", "id")
    ):
        missing[assignment.issue_id].current_assignments.append(assignment)


def current_recipients(issue):
    assignments = getattr(issue, "current_assignments", None)
    if assignments is None:
        assignments = list(issue.issue_assignee.select_related("assignee__avatar_asset").order_by("created_at", "id"))
    result = {}
    for assignment in sorted(assignments, key=lambda row: (row.created_at, str(row.pk))):
        if assignment.deleted_at is None:
            result.setdefault(assignment.assignee_id, assignment.assignee)
    if not result and getattr(issue, "assignee_id", None):
        result[issue.assignee_id] = issue.assignee
    return list(result.values())
