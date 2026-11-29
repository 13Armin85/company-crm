from django.db.models import Q

from .access_control import has_permission
from .project_visibility import visible_projects
from plane.db.models import IssueAssignee, Project, UserOrganizationRole, Workspace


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
    managed = managed_issue_q(user, workspace_row, request)
    if has_permission(user, workspace, "Issue.ViewAll", request=request):
        return queryset.filter(project_ok | assigned | managed).distinct()
    from .ticket_core import participant_q

    owners = (
        Q(created_by=user)
        | Q(issue_assignee__assignee=user, issue_assignee__deleted_at__isnull=True)
        | Q(project__created_by=user)
        | Q(project__project_lead=user)
    )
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
    # Ticket 5, decision 6: extension approvers and referral participants see the ticket
    # read-only even outside the project; editing still requires an owner relation.
    # Project membership grants read access to its tickets; mutation permissions
    # and stage field rules are checked separately by their endpoints.
    project_member = Q(project__isnull=False)
    return queryset.filter(
        (project_ok & (project_member | owners | queue)) | assigned | managed | participant_q(user, workspace_row)
    ).distinct()
