"""User-facing CRM events stored with the transaction that caused them."""

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from plane.db.models import (
    Issue,
    IssueAssignee,
    IssueSubscriber,
    Notification,
    TicketRoutingDecision,
    User,
    UserNotificationPreference,
    UserOrganizationRole,
    WorkspaceMember,
)


def ticket_notification_participant(user_id):
    assignments = IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee_id=user_id)
    referrals = TicketRoutingDecision.objects.filter(
        issue_id=OuterRef("pk"),
        referred_by_id=user_id,
        outcome=TicketRoutingDecision.Outcome.REFERRED,
    )
    return Q(created_by_id=user_id) | Q(assignee_id=user_id) | Q(Exists(assignments)) | Q(Exists(referrals))


def ticket_notification_recipients(issue):
    return {
        issue.created_by_id,
        issue.assignee_id,
        *IssueAssignee.objects.filter(issue=issue).values_list("assignee_id", flat=True),
        *TicketRoutingDecision.objects.filter(
            issue=issue, outcome=TicketRoutingDecision.Outcome.REFERRED
        ).values_list("referred_by_id", flat=True),
    } - {None}


def preference_field(sender, data=None):
    """Map a CRM event to the one optional inbox switch that controls it."""
    if sender == "crm:ticket:comment":
        return "comment"
    if sender == "crm:login":
        return "crm_security"
    if sender in {"crm:daily-idle-summary", "crm:dashboard-team", "crm:assistant"}:
        return "crm_team"
    if sender == "crm:workspace_task":
        field = ((data or {}).get("issue_activity") or {}).get("field")
        return {"assignees": "crm_routing", "state": "crm_ticket_status", "comment": "comment", "mention": "mention"}.get(field, "property_change")
    if sender.startswith("crm:routing:") or sender == "crm:ticket:referral":
        return "crm_routing"
    if sender.startswith(("crm:ticket:extension", "crm:ticket:overdue")):
        return "crm_deadline"
    if sender.startswith("crm:ticket:"):
        return "crm_ticket_status"
    if sender == "crm:workflow":
        return "crm_workflow_action"
    if sender == "crm:correspondence:action":
        return "crm_correspondence_action"
    if sender == "crm:correspondence:result":
        return "crm_correspondence_result"
    if sender == "crm:leave":
        return "crm_leave_result"
    if sender == "crm:daily_report:reminder":
        return "crm_daily_report"
    if sender.startswith("crm:portal:"):
        return "crm_portal"
    return None


def issue_activity_enabled(preference, field, completed=False):
    if field == "mention":
        return preference.mention
    if field == "state":
        return preference.crm_ticket_status and preference.state_change and (not completed or preference.issue_completed)
    if field == "comment":
        return preference.comment
    if field == "assignees":
        return preference.crm_routing
    return preference.property_change


def required_preferences(sender, data=None):
    """One event policy for producers and queued deliveries."""
    data = data or {}
    if sender.endswith(":mentioned"):
        return {"mention"}
    field = preference_field(sender, data)
    required = {field} if field else set()
    activity = data.get("issue_activity") or {}
    if sender == "crm:workspace_task" or sender.startswith("in_app:issue_activities:"):
        key = activity.get("field")
        if key == "state":
            required.update({"state_change", "crm_ticket_status"})
            from plane.utils.work_statuses import WORK_STATUSES
            terminal_values = {value for code, name, group in WORK_STATUSES if group in {"completed", "cancelled"} for value in (code, name)}
            terminal = activity.get("new_value") in terminal_values or (data.get("issue") or {}).get("state_group") in {"completed", "cancelled"}
            if terminal:
                required.add("issue_completed")
        elif key == "assignees":
            required.add("crm_routing")
        elif key == 'mention':
            required.add('mention')
        else:
            required.add("comment" if key == "comment" else "property_change")
    elif field == "crm_ticket_status":
        required.add("state_change")
    return required


def filter_notification_batch(rows):
    """Re-read switches at the final write, including long-running Celery batches."""
    rows = list(rows)
    ticket_ids = {row.entity_identifier for row in rows if row.entity_name == "issue" and row.entity_identifier}
    participants = {
        str(issue_id): {str(creator_id), str(assignee_id)}
        for issue_id, creator_id, assignee_id in Issue.objects.filter(pk__in=ticket_ids).values_list(
            "id", "created_by_id", "assignee_id"
        )
    }
    for issue_id, user_id in IssueAssignee.objects.filter(issue_id__in=ticket_ids).values_list("issue_id", "assignee_id"):
        participants.setdefault(str(issue_id), set()).add(str(user_id))
    referrals = TicketRoutingDecision.objects.filter(
        issue_id__in=ticket_ids, outcome=TicketRoutingDecision.Outcome.REFERRED, referred_by_id__isnull=False
    ).values_list("issue_id", "referred_by_id")
    for issue_id, user_id in referrals:
        participants.setdefault(str(issue_id), set()).add(str(user_id))
    rows = [
        row for row in rows
        if row.entity_name != "issue" or str(row.receiver_id) in participants.get(str(row.entity_identifier), ())
    ]
    disabled = {}
    for pref in UserNotificationPreference.objects.filter(user_id__in={r.receiver_id for r in rows}, workspace__isnull=True, project__isnull=True):
        disabled.setdefault(str(pref.user_id), set()).update(field.name for field in pref._meta.fields if field.get_internal_type() == "BooleanField" and not getattr(pref, field.name))
    return [row for row in rows if not required_preferences(row.sender, row.data).intersection(disabled.get(str(row.receiver_id), set()))]


def mark_notification_read(notification):
    notification.read_at = timezone.now()
    notification.save()


def mark_notification_rows_read(rows):
    return rows.update(read_at=timezone.now())


def _may_view_notification(user, workspace_id, entity_name, entity_id, sender="", data=None):
    """Check the source before creating a CRM notification or copying its text."""
    if not entity_id:
        return True
    extension_id = ((data or {}).get("crm_event") or {}).get("extension_id")
    if extension_id and sender in {"crm:ticket:extension", "crm:workflow"}:
        from plane.db.models import WorkflowExtension, Workspace
        from .ticket_core import approver_ok, extension_ticket, requester_can_view_extension_result
        try:
            extension = WorkflowExtension.objects.select_related("issue", "step_run__instance__entity", "step_run__assignee").filter(id=extension_id).first()
        except (ValueError, TypeError):
            extension = None
        workspace = Workspace.objects.get(pk=workspace_id)
        issue = extension_ticket(extension, workspace) if extension else None
        if issue and str(issue.id) == str(entity_id) and (
            approver_ok(user, extension, workspace) or requester_can_view_extension_result(user, extension, workspace)
        ):
            return True
    ticket = (
        Issue.objects.filter(workspace_id=workspace_id, id=entity_id)
        if entity_name in {"issue", "workspace_task", "workflow"}
        else Issue.objects.none()
    )
    if entity_name == "issue" or ticket.exists():
        from rest_framework.exceptions import NotFound, PermissionDenied

        from plane.db.models import Workspace
        from .ticket_core import visible_ticket

        if not ticket.filter(ticket_notification_participant(user.id)).exists():
            return False
        workspace = Workspace.objects.get(id=workspace_id)
        try:
            visible_ticket(workspace, user, entity_id)
            return True
        except (NotFound, PermissionDenied):
            return False
    if entity_name == "leave_request":
        from plane.db.models import LeaveRequest
        from .leave_requests import can_view

        row = LeaveRequest.objects.filter(workspace_id=workspace_id, id=entity_id).first()
        return bool(row and can_view(user, row))
    if entity_name == "workflow":
        from plane.db.models import WorkflowInstance
        from .workflow_engine import can_view_instance

        instance = WorkflowInstance.objects.filter(workspace_id=workspace_id, record_id=entity_id).order_by("-created_at").first()
        return bool(instance and can_view_instance(user, instance))
    return True


def notify_members(
    workspace_id,
    receiver_ids,
    *,
    actor_id,
    sender,
    entity_name,
    entity_id=None,
    project_id=None,
    title,
    message="",
    data=None,
    include_actor=False,
):
    receivers = (
        WorkspaceMember.objects.filter(
            workspace_id=workspace_id,
            member_id__in=set(receiver_ids),
            is_active=True,
            member__is_active=True,
            member__is_bot=False,
        )
        .values_list("member_id", flat=True)
        .distinct()
    )
    if actor_id and not include_actor:
        receivers = receivers.exclude(member_id=actor_id)
    receiver_ids = list(receivers)
    fields = required_preferences(sender, data)
    if fields:
        veto = Q(pk__in=[])
        for field in fields:
            veto |= Q(**{field: False})
        disabled = set(
            UserNotificationPreference.objects.filter(user_id__in=receiver_ids, workspace__isnull=True, project__isnull=True).filter(veto).values_list("user_id", flat=True)
        )
        receiver_ids = [user_id for user_id in receiver_ids if user_id not in disabled]
    if sender == "crm:workspace_task":
        from plane.utils.work_statuses import STATUS_CATEGORIES

        activity = (data or {}).get("issue_activity") or {}
        completed = activity.get("field") == "state" and STATUS_CATEGORIES.get(activity.get("new_value")) == "done"
        preferences = UserNotificationPreference.objects.filter(
            user_id__in=receiver_ids, workspace__isnull=True, project__isnull=True,
        )
        disabled = {p.user_id for p in preferences if not issue_activity_enabled(p, activity.get("field"), completed)}
        receiver_ids = [identifier for identifier in receiver_ids if identifier not in disabled]
    if sender.startswith("crm:") and entity_name in {"issue", "workspace_task", "leave_request", "workflow"}:
        users = User.objects.in_bulk(receiver_ids)
        receiver_ids = [
            user_id for user_id in receiver_ids
            if user_id in users and _may_view_notification(users[user_id], workspace_id, entity_name, entity_id, sender, data)
        ]
    return Notification.objects.bulk_create(
        [
            Notification(
                workspace_id=workspace_id,
                project_id=project_id,
                receiver_id=receiver_id,
                triggered_by_id=actor_id,
                sender=sender,
                entity_name=entity_name,
                entity_identifier=entity_id,
                title=title,
                message_stripped=message,
                data=data,
            )
            for receiver_id in receiver_ids
        ]
    )


def task_snapshot(task):
    return {
        "assignee_id": str(task.assignee_id) if task.assignee_id else None,
        "assignee_name": task.assignee.display_name if task.assignee_id else "",
        "state": task.status,
        "priority": task.priority,
        "target_date": task.target_date.isoformat() if task.target_date else None,
    }


def notify_workspace_task(task, actor_id, previous=None):
    current = task_snapshot(task)
    base = {"issue": {"name": task.name}, "crm_event": {"kind": "workspace_task"}}

    def emit(receivers, field, old_value, new_value, *, include_actor=False, **identifiers):
        notify_members(
            task.workspace_id,
            receivers,
            actor_id=actor_id,
            sender="crm:workspace_task",
            entity_name="workspace_task",
            entity_id=task.id,
            title="به‌روزرسانی کار",
            include_actor=include_actor,
            data={
                **base,
                "issue_activity": {
                    "field": field,
                    "verb": "updated",
                    "old_value": old_value,
                    "new_value": new_value,
                    **identifiers,
                },
            },
        )

    if previous is None or previous["assignee_id"] != current["assignee_id"]:
        emit([task.assignee_id], "assignees", "", current["assignee_name"], new_identifier=current["assignee_id"])
        if previous is not None:
            emit(
                [previous["assignee_id"]],
                "assignees",
                previous["assignee_name"],
                "",
                old_identifier=previous["assignee_id"],
                include_actor=True,
            )
    if previous is not None:
        receivers = [task.assignee_id]
        if task.created_by_id:
            receivers.append(task.created_by_id)
        for field in ("state", "priority", "target_date"):
            if previous[field] != current[field]:
                emit(receivers, field, previous[field], current[field])


def subscribe_assignee(issue, user_id):
    if not issue.project_id:
        return  # issue_subscribers.project_id is NOT NULL; standalone work has no subscriber row
    IssueSubscriber.objects.get_or_create(
        issue=issue,
        subscriber_id=user_id,
        defaults={"workspace_id": issue.workspace_id, "project_id": issue.project_id},
    )


def notify_routed_issue(issue, assignee_id, actor_id):
    subscribe_assignee(issue, assignee_id)
    notify_members(
        issue.workspace_id,
        [assignee_id],
        actor_id=actor_id,
        sender="crm:routing:assigned",
        project_id=issue.project_id,
        entity_name="issue",
        entity_id=issue.id,
        title="واگذاری کار",
        data={
            "issue": {"name": issue.name},
            "issue_activity": {
                "field": "assignees",
                "verb": "updated",
                "old_value": "",
                "new_value": "شما",
                "new_identifier": str(assignee_id),
            },
        },
    )


def notify_role_queue(entry, actor_id):
    from .access_control import has_permission
    from .project_visibility import visible_projects
    from plane.db.models import Project

    members = WorkspaceMember.objects.filter(
        workspace_id=entry.issue.workspace_id,
        is_active=True,
        member__is_active=True,
        member__is_bot=False,
        member_id__in=UserOrganizationRole.objects.filter(
            workspace_id=entry.issue.workspace_id,
            role=entry.required_role,
            role__is_active=True,
            is_active=True,
        ).values("user_id"),
    ).select_related("member")
    receivers = [
        row.member_id for row in members
        if has_permission(row.member, entry.issue.workspace_id, "Routing.Queue.View")
        and (
            not entry.issue.project_id
            or visible_projects(
                Project.objects.filter(id=entry.issue.project_id, workspace_id=entry.issue.workspace_id),
                row.member, entry.issue.workspace.slug,
            ).exists()
        )
    ]
    notify_members(
        entry.issue.workspace_id,
        receivers,
        actor_id=actor_id,
        sender="crm:routing:queued",
        project_id=entry.issue.project_id,
        entity_name="issue",
        entity_id=entry.issue_id,
        title="کار جدید در صف نقش شما",
        message=f"کار «{entry.issue.name}» در صف نقش «{entry.required_role.name}» آمادهٔ پذیرش است.",
        data={"issue": {"name": entry.issue.name}, "crm_event": {"kind": "queued"}},
    )


def notify_queue_claim(entry, actor_id):
    subscribe_assignee(entry.issue, actor_id)
    receivers = [entry.issue.created_by_id] if entry.issue.created_by_id else []
    notify_members(
        entry.issue.workspace_id,
        receivers,
        actor_id=actor_id,
        sender="crm:routing:claimed",
        project_id=entry.issue.project_id,
        entity_name="issue",
        entity_id=entry.issue_id,
        title="پذیرش کار از صف",
        data={"issue": {"name": entry.issue.name}, "crm_event": {"kind": "claimed"}},
    )


@transaction.atomic
def notify_login(user, request):
    if not user.is_active or user.is_bot:
        return
    agent = request.META.get("HTTP_USER_AGENT", "").lower()
    browser = next(
        (
            label
            for token, label in [
                ("edg/", "اج"),
                ("firefox/", "فایرفاکس"),
                ("chrome/", "کروم"),
                ("safari/", "سافاری"),
            ]
            if token in agent
        ),
        "مرورگر",
    )
    device = next(
        (
            label
            for token, label in [
                ("android", "اندروید"),
                ("iphone", "آیفون"),
                ("ipad", "آیپد"),
                ("windows", "ویندوز"),
                ("macintosh", "مک"),
                ("linux", "لینوکس"),
            ]
            if token in agent
        ),
        "دستگاه شما",
    )
    workspace_ids = (
        WorkspaceMember.objects.filter(member=user, is_active=True).values_list("workspace_id", flat=True).distinct()
    )
    for workspace_id in workspace_ids:
        notify_members(
            workspace_id,
            [user.id],
            actor_id=user.id,
            sender="crm:login",
            entity_name="account",
            entity_id=user.id,
            title="ورود تازه به حساب شما",
            include_actor=True,
            message=f"ورود موفق به حساب شما با {browser} در {device} ثبت شد.",
            data={"crm_event": {"kind": "login", "browser": browser, "device": device}},
        )
