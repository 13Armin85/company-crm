from django.db import transaction
from uuid import UUID
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError

from plane.db.models import Project, ProjectMember, User, WorkspaceMember


def responsible_projects(user, workspace):
    workspace_id = getattr(workspace, "pk", workspace)
    if isinstance(workspace_id, str):
        try:
            workspace_id = UUID(workspace_id)
        except ValueError:
            pass
    scope = {"workspace__slug": workspace_id} if isinstance(workspace_id, str) else {"workspace_id": workspace_id}
    return Project.objects.filter(
        **scope, responsibles=user, responsibles__is_active=True, archived_at__isnull=True,
        workspace__workspace_member__member=user,
        workspace__workspace_member__is_active=True,
        workspace__workspace_member__deleted_at__isnull=True,
    ).distinct()


def is_responsible(user, project):
    return bool(project and user.is_active and responsible_projects(user, project.workspace_id).filter(pk=project.pk).exists())


def set_responsibles(workspace, actor, project_id, identifiers, request=None):
    from .task_policy import is_workspace_administrator
    from .access_mutations import audit_access, normalize_ids
    from django.core.exceptions import ValidationError as DjangoValidationError
    if not actor.is_active or not WorkspaceMember.objects.filter(workspace=workspace, member=actor, is_active=True).exists():
        raise PermissionDenied()
    try:
        ids = normalize_ids(identifiers, "responsible_ids")
    except DjangoValidationError as error:
        raise ValidationError(error.message_dict)
    if len(ids) > 50:
        raise ValidationError({"responsible_ids": "حداکثر ۵۰ مسئول انتخاب کنید."})
    users = list(User.objects.filter(pk__in=ids, is_active=True, is_bot=False,
        member_workspace__workspace=workspace, member_workspace__is_active=True).distinct())
    if len(users) != len(ids):
        raise ValidationError({"responsible_ids": "مسئول باید عضو فعال همین شرکت باشد."})
    with transaction.atomic():
        project = get_object_or_404(Project.objects.select_for_update(), workspace=workspace, pk=project_id)
        if project.created_by_id != actor.pk and not is_workspace_administrator(actor, workspace):
            raise PermissionDenied("فقط سازندهٔ پروژه و مدیر سامانه می‌توانند مسئولان پروژه را تعیین کنند.")
        before = list(map(str, project.responsibles.values_list("id", flat=True)))
        project.responsibles.set(users)
        for user in users:
            memberships = ProjectMember.all_objects.filter(workspace=workspace, project=project, member=user)
            membership = memberships.filter(deleted_at__isnull=True).first() or memberships.order_by('-updated_at').first()
            if membership is None:
                membership = ProjectMember(workspace=workspace, project=project, member=user, role=15)
            membership.is_active = True
            membership.deleted_at = None
            membership.role = max(membership.role, 15)
            membership.save()
        if request is not None:
            audit_access(request, workspace, "project.responsibles_changed", project.pk,
                changes={"before": before, "after": list(map(str, ids))})
    return {"responsible_ids": list(map(str, ids))}
