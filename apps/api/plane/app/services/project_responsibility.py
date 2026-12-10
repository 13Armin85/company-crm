from django.db import transaction
from uuid import UUID
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError

from plane.db.models import Project, ProjectMember, User, WorkspaceMember


def eligible_project_managers(workspace, project_id):
    """Management can only be assigned after active project membership exists."""
    return User.objects.filter(
        is_active=True, is_bot=False,
        member_workspace__workspace=workspace,
        member_workspace__is_active=True,
        member_workspace__deleted_at__isnull=True,
        id__in=ProjectMember.objects.filter(
            workspace=workspace, project_id=project_id, is_active=True,
        ).values("member_id"),
    ).distinct()


def validate_project_lead(project, lead):
    if lead is not None and (project is None or not eligible_project_managers(
        project.workspace_id, project.pk,
    ).filter(pk=lead.pk).exists()):
        raise ValidationError({"project_lead": "ابتدا فرد را به اعضای این پروژه اضافه کنید، سپس مدیر پروژه را انتخاب کنید."})


def revoke_project_management(workspace, user_id, project_id=None):
    projects = Project.objects.filter(workspace=workspace)
    if project_id is not None:
        projects = projects.filter(pk=project_id)
    Project.responsibles.through.objects.filter(project_id__in=projects.values("id"), user_id=user_id).delete()
    projects.filter(project_lead_id=user_id).update(project_lead=None)


def responsible_projects(user, workspace):
    workspace_id = getattr(workspace, "pk", workspace)
    if isinstance(workspace_id, str):
        try:
            workspace_id = UUID(workspace_id)
        except ValueError:
            pass
    scope = {"workspace__slug": workspace_id} if isinstance(workspace_id, str) else {"workspace_id": workspace_id}
    return Project.objects.filter(
        **scope, responsibles=user, responsibles__is_active=True, responsibles__is_bot=False, archived_at__isnull=True,
        workspace__workspace_member__member=user,
        workspace__workspace_member__is_active=True,
        workspace__workspace_member__deleted_at__isnull=True,
        id__in=ProjectMember.objects.filter(
            member=user, is_active=True, **scope,
        ).values("project_id"),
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
    with transaction.atomic():
        project = get_object_or_404(Project.objects.select_for_update(), workspace=workspace, pk=project_id)
        if project.created_by_id != actor.pk and not is_workspace_administrator(actor, workspace):
            raise PermissionDenied("فقط سازندهٔ پروژه و مدیر سامانه می‌توانند مسئولان پروژه را تعیین کنند.")
        users = list(eligible_project_managers(workspace, project.pk).filter(pk__in=ids))
        if len(users) != len(ids):
            raise ValidationError({"responsible_ids": "ابتدا فرد را به اعضای این پروژه اضافه کنید، سپس مسئول پروژه را انتخاب کنید."})
        before = list(map(str, project.responsibles.values_list("id", flat=True)))
        project.responsibles.set(users)
        if request is not None:
            audit_access(request, workspace, "project.responsibles_changed", project.pk,
                changes={"before": before, "after": list(map(str, ids))})
    return {"responsible_ids": list(map(str, ids))}
