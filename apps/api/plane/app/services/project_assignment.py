"""Project owners can reassign project work without editing other people's status."""

from uuid import UUID

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from plane.db.models import Project, ProjectMember, WorkspaceMember
from .task_policy import is_workspace_administrator


def organizational_recipient_ids(workspace, subjects, request=None):
    """Managers already authorized over the ticket's people, from the live chart."""
    from .access_control import manager_chains

    return {
        str(manager_id)
        for subject in subjects
        for _, chain in manager_chains(subject, workspace, request=request)
        for manager_id, _ in chain
    }


def project_manager_recipient_ids(workspace, project_id, request=None):
    from types import SimpleNamespace
    from plane.db.models import User

    people = ProjectMember.objects.filter(
        workspace=workspace,
        project_id=project_id,
        is_active=True,
        role__gte=15,
        member__is_active=True,
        member__is_bot=False,
        member_id__in=WorkspaceMember.objects.filter(workspace=workspace, is_active=True).values("member_id"),
    ).values_list("member_id", flat=True)
    return organizational_recipient_ids(
        workspace,
        [User(pk=uid) for uid in people],
        request or SimpleNamespace(),
    )


def validate_project_recipients(workspace, project_id, recipients, *, subjects=(), request=None):
    from plane.db.models import Workspace

    if isinstance(workspace, str):
        workspace = Workspace.objects.get(slug=workspace)
    supplied = set(map(str, recipients))
    active = set(
        map(
            str,
            WorkspaceMember.objects.filter(
                workspace=workspace,
                member_id__in=supplied,
                is_active=True,
                member__is_active=True,
                member__is_bot=False,
            ).values_list("member_id", flat=True),
        )
    )
    if active != supplied:
        raise ValidationError({"assignee_id": "گیرنده باید عضو فعال همین شرکت باشد."})
    if not Project.objects.filter(workspace=workspace, pk=project_id).exists():
        raise ValidationError({"project": "پروژهٔ انتخاب‌شده در این شرکت وجود ندارد."})
    members = set(
        map(
            str,
            ProjectMember.objects.filter(
                workspace=workspace,
                project_id=project_id,
                member_id__in=supplied,
                is_active=True,
                role__gte=15,
            ).values_list("member_id", flat=True),
        )
    )
    missing = supplied - members
    if missing:
        raise ValidationError({"assignee_id": "گیرنده باید عضو فعال پروژه یا مدیر سازمانی مرتبط با این تیکت باشد."})


def is_project_assignment_manager(user, slug, project_id):
    if is_workspace_administrator(user, slug):
        return True
    return (
        WorkspaceMember.objects.filter(workspace__slug=slug, member=user, is_active=True).exists()
        and ProjectMember.objects.filter(
            workspace__slug=slug, project_id=project_id, member=user, is_active=True
        ).exists()
        and Project.objects.filter(workspace__slug=slug, pk=project_id)
        .filter(Q(created_by=user) | Q(project_lead=user))
        .exists()
    )


def validate_project_transfer(slug, project_id, recipients):
    if not isinstance(recipients, list) or len(recipients) != 1:
        raise ValidationError({"assignees": "Select exactly one active project member."})
    try:
        recipient_id = UUID(str(recipients[0]))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError({"assignees": "Invalid recipient identifier."}) from exc
    active_members = WorkspaceMember.objects.filter(
        workspace__slug=slug,
        is_active=True,
        member__is_active=True,
        member__is_bot=False,
    ).values("member_id")
    if not ProjectMember.objects.filter(
        workspace__slug=slug,
        project_id=project_id,
        member_id=recipient_id,
        member_id__in=active_members,
        is_active=True,
        role__gte=15,
    ).exists():
        raise ValidationError({"assignees": "The recipient must be an active member of this project."})
