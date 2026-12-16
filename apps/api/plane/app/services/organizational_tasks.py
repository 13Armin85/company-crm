"""Ticket authority derived from active organizational management, never role labels."""

from django.db.models import Exists, OuterRef, Q

from plane.db.models import (
    IssueAssignee,
    OrganizationUnit,
    OrganizationUnitMember,
    ProjectMember,
    Workspace,
    WorkspaceMember,
)


def manager_scope(user, workspace, request=None):
    from .entity_schema import schema_request_cache

    read_cache = schema_request_cache.get()
    cache = (
        read_cache.setdefault("unit_task_scopes", {})
        if read_cache is not None
        else getattr(request, "_crm_unit_task_scope", {})
        if request
        else {}
    )
    if isinstance(workspace, str):
        workspaces = read_cache.setdefault("permission_workspaces", {}) if read_cache is not None else {}
        if workspace not in workspaces:
            workspaces[workspace] = Workspace.objects.filter(slug=workspace).first()
        workspace = workspaces[workspace]
    if workspace is None:
        return None
    key = (str(user.pk), str(workspace.pk))
    if key in cache:
        return cache[key]
    result = None
    if user.is_active and WorkspaceMember.objects.filter(workspace=workspace, member=user, is_active=True).exists():
        units = list(
            OrganizationUnit.objects.filter(workspace=workspace, is_active=True).values("id", "parent_id", "manager_id")
        )
        direct = {unit["id"] for unit in units if unit["manager_id"] == user.pk}
        if direct:
            descendants = set(direct)
            while True:
                expanded = descendants | {unit["id"] for unit in units if unit["parent_id"] in descendants}
                if expanded == descendants:
                    break
                descendants = expanded
            people = set(
                OrganizationUnitMember.objects.filter(
                    unit_id__in=descendants, is_active=True, user__is_active=True
                ).values_list("user_id", flat=True)
            )
            people.update(unit["manager_id"] for unit in units if unit["id"] in descendants and unit["manager_id"])
            people.intersection_update(
                WorkspaceMember.objects.filter(workspace=workspace, is_active=True, member__is_active=True).values_list(
                    "member_id", flat=True
                )
            )
            projects = list(
                ProjectMember.objects.filter(
                    workspace=workspace, member=user, is_active=True, project__archived_at__isnull=True
                ).values_list("project_id", flat=True)
            )
            result = {"people": people, "projects": projects, "units": descendants}
    cache[key] = result
    if request is not None:
        request._crm_unit_task_scope = cache
    return result


def manager_ticket_q(user, workspace, request=None):
    scope = manager_scope(user, workspace, request)
    if not scope:
        return Q(pk__in=[])
    assigned = IssueAssignee.objects.filter(assignee_id__in=scope["people"], deleted_at__isnull=True).values("issue_id")
    active = IssueAssignee.objects.filter(issue_id=OuterRef("pk"), deleted_at__isnull=True)
    return (
        Q(project_id__in=scope["projects"])
        | Q(created_by_id__in=scope["people"])
        | (Q(assignee_id__in=scope["people"]) & ~Q(Exists(active)))
        | Q(pk__in=assigned)
    )


def can_manage_ticket(user, issue, request=None):
    from plane.db.models import Issue

    cache = getattr(request, "_crm_unit_ticket_actions", {}) if request else {}
    key = (str(user.pk), str(issue.pk))
    if key not in cache:
        scope = manager_scope(user, issue.workspace, request)
        cache[key] = bool(
            scope
            and (
                issue.project_id in scope["projects"]
                or issue.created_by_id in scope["people"]
                or Issue.objects.filter(workspace=issue.workspace, pk=issue.pk)
                .filter(manager_ticket_q(user, issue.workspace, request))
                .exists()
            )
        )
    if request is not None:
        request._crm_unit_ticket_actions = cache
    return cache[key]
