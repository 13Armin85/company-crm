"""Bounded ticket actions; reuse record and referral policies for every row."""

from django.db import transaction
from django.db.models import Exists, F, OuterRef, Q
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import PermissionDenied, ValidationError

from plane.db.models import EntityRecord, Issue, IssueAssignee, WorkflowExtension
from plane.utils.work_statuses import WORK_STATUSES
from . import ticket_core as core


def administrator_candidates(workspace):
    """Compatibility name for permission-configured extension reviewers."""
    from .extension_access import reviewers

    return reviewers(workspace)


def action_center(workspace, actor, request):
    from .task_visibility import visible_issues
    from plane.db.models import UserNotificationPreference

    assigned = IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee=actor)
    pending = WorkflowExtension.objects.filter(issue_id=OuterRef("pk"), status="pending")
    rows = visible_issues(
        Issue.objects.filter(workspace=workspace, is_draft=False), actor, workspace.slug, request=request
    )
    rows = (
        rows.filter(Q(Exists(assigned)) | Q(assignee=actor))
        .filter(core.overdue_q(), target_at__isnull=False, target_anchor_at__isnull=False)
        .filter(~Exists(pending))
        .select_related("state")
        .order_by("target_at", "id")
    )
    if UserNotificationPreference.objects.filter(user=actor, workspace=None, project=None, crm_deadline=False).exists():
        rows = rows.none()
    overdue = [row for row in rows[:20] if core.is_overdue(row)]
    numbers = dict(
        EntityRecord.objects.filter(
            workspace=workspace,
            entity__code="ticket",
            source_id__in=[row.id for row in overdue],
        ).values_list("source_id", "number")
    )
    return {
        "admins": [
            {"id": str(u.id), "title": core.user_name(u)}
            for u in administrator_candidates(workspace).exclude(id=actor.id)
        ],
        "overdue": [
            {
                "id": str(row.id),
                "number": numbers.get(row.id) or f"#{row.sequence_id}",
                "title": row.name,
                "target_at": row.target_at.isoformat() if row.target_at else None,
            }
            for row in overdue
        ],
    }


def selected_administrators(workspace, actor, values):
    from .extension_access import selected_reviewers

    return selected_reviewers(workspace, actor, values)


def bulk_update(workspace, actor, data, request):
    from .access_mutations import normalize_ids
    from .entity_records import save_record

    try:
        ids = normalize_ids(data.get("ids"), "ids")
    except DjangoValidationError as exc:
        raise ValidationError(exc.message_dict)
    if not ids or len(ids) > 50:
        raise ValidationError({"ids": "بین یک تا ۵۰ تیکت انتخاب کنید."})
    action = data.get("action")
    if action not in {"refer", "status"}:
        raise ValidationError({"action": "عملیات معتبر نیست."})
    titles = {code: title for code, title, _ in WORK_STATUSES}
    requested_status = data.get("status")
    if action == "status" and (
        not isinstance(requested_status, str)
        or not 1 <= len(requested_status) <= 80
        or (len(ids) > 1 and requested_status not in titles)
    ):
        raise ValidationError({"status": "وضعیت معتبر نیست."})
    # Lock in the same order as entity saves and referrals, and commit all or none.
    from .ticket_batch_context import ticket_batch, next_ticket, ticket_write

    with transaction.atomic(), ticket_batch(), ticket_write("bulk"):
        entity = core.root_entity(workspace.id)
        for identifier in sorted(ids, key=str):
            core.lock_ticket(workspace.id, identifier)
        locked = list(Issue.objects.select_for_update().filter(workspace=workspace, id__in=ids).order_by("id"))
        if len(locked) != len(ids):
            raise ValidationError({"ids": "یک یا چند تیکت در دسترس نیست؛ هیچ تغییری ثبت نشد."})
        # One atomic command has one final state per ticket. Avoid starting and
        # stopping dozens of clocks for the same owner inside that transaction.
        # Running workflows keep their explicit transition triggers unchanged.
        policy_queued = set()
        if action == "status" and requested_status == "in_progress" and len(ids) > 1:
            from collections import defaultdict
            from plane.db.models import WorkflowInstance

            owners = defaultdict(set)
            for iid, uid in IssueAssignee.objects.filter(issue_id__in=ids).values_list("issue_id", "assignee_id"):
                owners[iid].add(uid)
            last = {}
            for item in locked:
                if not owners[item.pk] and item.assignee_id:
                    owners[item.pk].add(item.assignee_id)
                for uid in owners[item.pk]:
                    last[uid] = item.pk
            workflow_ids = set(
                WorkflowInstance.objects.filter(
                    workspace=workspace, record_id__in=ids, entity__adapter__in=["ticket", "task"], status="running"
                ).values_list("record_id", flat=True)
            )
            policy_queued = {
                item.pk
                for item in locked
                if item.pk not in workflow_ids and any(last[uid] != item.pk for uid in owners[item.pk])
            }
        for issue in locked:
            next_ticket()
            issue = core.visible_ticket(workspace, actor, issue.id, request)
            revisions = data.get("revisions", {})
            if not isinstance(revisions, dict):
                raise ValidationError({"revisions": "فهرست نسخه‌های تیکت‌ها معتبر نیست."})
            core.check_ticket_revision(issue, {"revision": revisions.get(str(issue.id))})
            if action == "refer":
                core.refer(
                    workspace,
                    actor,
                    issue.id,
                    {"user_id": data.get("user_id"), "reason": data.get("reason", "")},
                    request,
                )
            else:
                row = EntityRecord.all_objects.filter(entity=entity, source_id=issue.id).first()
                if row and row.deleted_at is not None:
                    # The native ticket is active and visible. Reuse its historical
                    # form record and reserved number instead of creating duplicates.
                    EntityRecord.all_objects.filter(pk=row.pk).update(deleted_at=None)
                    row.deleted_at = None
                status = core.status_payload(issue, actor, request)
                if not status["can_change"]:
                    raise PermissionDenied("اجازهٔ تغییر وضعیت یک یا چند تیکت را ندارید؛ هیچ تغییری ثبت نشد.")
                option = next(
                    (o for o in status["options"] if o["id"] == requested_status or o.get("code") == requested_status),
                    None,
                )
                if option is None:
                    raise ValidationError(
                        {"status": "این وضعیت برای یکی از تیکت‌ها تعریف نشده است؛ هیچ تغییری ثبت نشد."}
                    )
                if issue.pk in policy_queued:
                    option = next(
                        (
                            entry
                            for entry in status["options"]
                            if entry["id"] == "queued" or entry.get("code") == "queued"
                        ),
                        None,
                    )
                    if option is None:
                        raise ValidationError(
                            {"status": "برای اجرای سیاست تک‌تیکت، وضعیت «در صف انجام» باید در همین پروژه موجود باشد."}
                        )
                save_record(
                    entity,
                    actor,
                    {"revision": issue.revision, "values": {status["field"]: option["id"]}, "surface": "table"},
                    request=request,
                    identifier=issue.id,
                    include_record=False,
                )
        final = list(
            Issue.objects.filter(workspace=workspace, id__in=ids).values(
                "id", "state_id", "status", "revision", "completed_at", "updated_at",
                state_code=F("state__semantic_code"), state_name=F("state__name"),
                state_group=F("state__group"), state_color=F("state__color"),
            )
        )
    return {"ids": [str(identifier) for identifier in ids], "count": len(ids), "records": final}
