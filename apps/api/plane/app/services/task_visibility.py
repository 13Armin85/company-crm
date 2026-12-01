from django.db.models import Q

from .access_control import has_permission
from .project_visibility import visible_projects
from plane.db.models import IssueAssignee, IssueActivity, Notification, Project, TicketRoutingDecision, UserOrganizationRole, Workspace


def managed_issue_q(user, workspace, request=None):
    """Tickets owned by people below a unit manager, including other projects."""
    from .leave_requests import managed_user_ids

    workspace_row = Workspace.objects.filter(slug=workspace).first() if isinstance(workspace, str) else workspace
    if workspace_row is None:
        return Q(pk__in=[])
    people = managed_user_ids(user, workspace_row, request)
    if not people:
        return Q(pk__in=[])
    assigned = IssueAssignee.objects.filter(assignee_id__in=people).values("issue_id")
    return Q(created_by_id__in=people) | Q(assignee_id__in=people) | Q(pk__in=assigned)


def personal_issue_q(user, workspace):
    """Current and historical participation, never blanket project/team membership."""
    slug = workspace if isinstance(workspace, str) else workspace.slug
    assignments = IssueAssignee.all_objects.filter(workspace__slug=slug, assignee=user).values("issue_id")
    activity = IssueActivity.all_objects.filter(workspace__slug=slug, field="assignees").filter(
        Q(old_identifier=user.id) | Q(new_identifier=user.id)
    ).values("issue_id")
    notices = Notification.all_objects.filter(
        workspace__slug=slug, receiver=user, entity_name="workspace_task", sender="crm:workspace_task",
        data__issue_activity__field="assignees",
    ).filter(Q(data__issue_activity__new_identifier=str(user.id)) | Q(data__issue_activity__old_identifier=str(user.id))).values("entity_identifier")
    referrals = TicketRoutingDecision.objects.filter(issue__workspace__slug=slug).filter(
        Q(referred_by=user) | Q(assigned_user=user)
    ).values("issue_id")
    return (Q(created_by=user) | Q(assignee=user) | Q(pk__in=assignments) | Q(pk__in=activity)
            | Q(pk__in=notices) | Q(pk__in=referrals))


def visible_issues(queryset, user, workspace, *, request=None):
    project_ok = Q(project__isnull=True) | Q(
        project_id__in=visible_projects(
            Project.objects.filter(workspace__slug=workspace),
            user,
            workspace,
        ).values("id")
    )
    assigned = Q(issue_assignee__assignee=user, issue_assignee__deleted_at__isnull=True)
    workspace_row = Workspace.objects.filter(slug=workspace).first() if isinstance(workspace, str) else workspace
    if has_permission(user, workspace, "Issue.ViewAll", request=request):
        managed = managed_issue_q(user, workspace_row, request)
        return queryset.filter(project_ok | assigned | managed).distinct()
    from .ticket_core import participant_q

    queue = Q(pk__in=[])
    if has_permission(user, workspace, "Routing.Queue.View", request=request):
        roles = UserOrganizationRole.objects.filter(
            workspace=workspace_row, user=user, is_active=True,
            role__is_active=True, deleted_at__isnull=True,
        ).values("role_id")
        queue = Q(
            role_queue_entries__status="open",
            role_queue_entries__deleted_at__isnull=True,
            role_queue_entries__required_role_id__in=roles,
        )
    # Queue/approval access is explicit and scoped to that particular record.
    return queryset.filter(
        personal_issue_q(user, workspace) | (project_ok & queue) | participant_q(user, workspace_row)
    ).distinct()
