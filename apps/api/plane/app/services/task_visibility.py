from django.db.models import Exists, OuterRef, Q

from .access_control import has_permission, resolve_workspace
from .project_visibility import project_scoped_rows, visible_projects
from plane.db.models import (
    IssueAssignee,
    IssueActivity,
    Notification,
    Project,
    TicketRoutingDecision,
    TicketRoleQueueEntry,
    WorkflowExtension,
    WorkflowStepRun,
    UserOrganizationRole,
)


def managed_issue_q(user, workspace, request=None):
    """Tickets owned by people below a unit manager, including other projects."""
    from .leave_requests import managed_user_ids

    workspace_row = resolve_workspace(workspace, request)
    if workspace_row is None:
        return Q(pk__in=[])
    people = managed_user_ids(user, workspace_row, request)
    if not people:
        return Q(pk__in=[])
    assigned = IssueAssignee.objects.filter(assignee_id__in=people).values("issue_id")
    return Q(created_by_id__in=people) | Q(assignee_id__in=people) | Q(pk__in=assigned)


def current_assignee_q(user_ids):
    """Use the standalone foreign key only when no active assignment rows exist."""
    active = IssueAssignee.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True)
    return Q(Exists(active.filter(assignee_id__in=user_ids))) | (
        ~Q(Exists(active)) & Q(assignee_id__in=user_ids)
    )


def personal_issue_q(user, workspace):
    """Current and historical participation, never blanket project/team membership."""
    slug = workspace if isinstance(workspace, str) else workspace.slug
    assignments = IssueAssignee.all_objects.filter(workspace__slug=slug, assignee=user).values("issue_id")
    activity = (
        IssueActivity.all_objects.filter(workspace__slug=slug, field="assignees")
        .filter(Q(old_identifier=user.id) | Q(new_identifier=user.id))
        .values("issue_id")
    )
    notices = (
        Notification.all_objects.filter(
            workspace__slug=slug,
            receiver=user,
            entity_name="workspace_task",
            sender="crm:workspace_task",
            data__issue_activity__field="assignees",
        )
        .filter(
            Q(data__issue_activity__new_identifier=str(user.id)) | Q(data__issue_activity__old_identifier=str(user.id))
        )
        .values("entity_identifier")
    )
    referrals = (
        TicketRoutingDecision.objects.filter(issue__workspace__slug=slug)
        .filter(Q(referred_by=user) | Q(assigned_user=user))
        .values("issue_id")
    )
    return (
        Q(created_by=user)
        | Q(assignee=user)
        | Q(pk__in=assignments)
        | Q(pk__in=activity)
        | Q(pk__in=notices)
        | Q(pk__in=referrals)
    )


def visible_issues(queryset, user, workspace, *, request=None, personal_only=False):
    queryset = project_scoped_rows(queryset, user, workspace)
    if personal_only:
        queryset = queryset.filter(personal_issue_q(user, workspace))
    if not has_permission(user, workspace, "Issue.View", request=request):
        return queryset.none()
    all_projects = has_permission(user, workspace, "Issue.ViewAll", request=request)
    unprojected = has_permission(user, workspace, "Issue.ViewUnprojected", request=request)
    if all_projects and unprojected:
        return queryset
    granted = Q(pk__in=[])
    from .project_responsibility import responsible_projects

    if has_permission(user, workspace, "Issue.ViewManagedProjects", request=request):
        granted |= Q(project_id__in=responsible_projects(user, workspace).values("id"))
    if all_projects:
        granted |= Q(project__isnull=False)
    if unprojected:
        granted |= Q(project__isnull=True)
    project_ok = Q(project__isnull=True) | Q(
        project_id__in=visible_projects(
            Project.objects.filter(workspace__slug=workspace),
            user,
            workspace,
        ).values("id")
    )
    workspace_row = resolve_workspace(workspace, request)
    from .ticket_core import participant_q
    from .organizational_tasks import manager_ticket_q

    queue = Q(pk__in=[])
    workflow = Q(pk__in=[])
    if has_permission(user, workspace, "Workflow.View", request=request):
        workflow = Q(
            Exists(
                WorkflowStepRun.objects.filter(
                    instance__workspace=workspace_row,
                    instance__entity__adapter="ticket",
                    instance__record_id=OuterRef("pk"),
                    instance__status="running",
                    status="active",
                    assignee=user,
                )
            )
        ) & Q(Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk"), assignee=user)))
    if has_permission(user, workspace, "Routing.Queue.View", request=request):
        roles = UserOrganizationRole.objects.filter(
            workspace=workspace_row,
            user=user,
            is_active=True,
            role__is_active=True,
            deleted_at__isnull=True,
        ).values("role_id")
        queue = Q(
            Exists(
                TicketRoleQueueEntry.objects.filter(
                    issue_id=OuterRef("pk"),
                    status="open",
                    required_role_id__in=roles,
                )
            )
        )
    # Queue/approval access is explicit and scoped to that particular record.
    return queryset.filter(
        granted
        | managed_issue_q(user, workspace_row, request)
        | manager_ticket_q(user, workspace_row, request)
        | workflow
        | Q(Exists(WorkflowExtension.objects.filter(issue_id=OuterRef("pk"), recipients=user, status="pending")))
        | (
            project_ok
            & (
                Q()
                if personal_only
                else (personal_issue_q(user, workspace) | queue | participant_q(user, workspace_row))
            )
        )
    ).distinct()
