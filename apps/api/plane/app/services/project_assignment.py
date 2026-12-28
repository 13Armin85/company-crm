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
        raise ValidationError({"assignee_id": "گیرنده باید عضو فعال پروژهٔ انتخاب‌شده باشد."})


def _active_project_recipient_ids(project, candidates):
    try:
        candidates = [UUID(str(candidate)) for candidate in candidates]
    except (ValueError, TypeError, AttributeError):
        return set()
    return set(
        map(
            str,
            ProjectMember.objects.filter(
                workspace_id=project.workspace_id,
                project=project,
                is_active=True,
                role__gte=15,
                member__is_active=True,
                member__is_bot=False,
                member_id__in=WorkspaceMember.objects.filter(
                    workspace_id=project.workspace_id, is_active=True, member_id__in=candidates
                ).values("member_id"),
            ).values_list("member_id", flat=True),
        )
    )


def project_workflow_default_recipient(entity, subtype, project):
    """Use the published entry or its unambiguous first handoff as a form default."""
    from . import workflow_engine as engine

    kind = None if not subtype or engine.is_fast_path_ticket_type(subtype) else "standard"
    definition = engine.definition_for(entity, subtype, kind, project_id=project.pk)
    if definition is None or definition.project_id != project.pk:
        return None
    version = engine.published_version(definition)
    if version is None:
        return None
    graph = version.graph
    start = engine.start_step(graph)
    if start is None:
        return None
    initial_rule = start.get("assignee") or {}
    if initial_rule.get("type") == "user":
        rules = [initial_rule]
    else:
        steps = engine.steps_of(graph)
        destinations = (
            steps.get(edge.get("to"), {})
            for edge in engine.transitions_from(graph, start["code"])
            if edge.get("kind") in {"advance", "refer", "approve"}
        )
        rules = [step.get("assignee") or {} for step in destinations if step.get("type") != "end"]
    if not rules or any(rule.get("type") != "user" or not rule.get("user_id") for rule in rules):
        return None
    candidates = {str(rule["user_id"]) for rule in rules}
    if len(candidates) == 1 and _active_project_recipient_ids(project, candidates) == candidates:
        return next(iter(candidates))
    return None


def reconcile_project_recipient_defaults(entity, subtype, project, user, fields, values, submitted):
    """Replace stale defaults without changing a user's explicit recipient selection."""
    from .entity_records import default_value
    from .workflow_engine import recipient_field

    def identifiers(value):
        return {str(item) for item in (value if isinstance(value, list) else [value] if value else [])}

    for code, field in fields.items():
        if not field.get("is_active") or field.get("hidden_from_form") or not recipient_field(entity, field):
            continue
        selected = identifiers(values.get(code))
        if code in submitted and selected != identifiers(default_value(field, user, entity)):
            continue
        if selected and _active_project_recipient_ids(project, selected) == selected:
            continue
        config = field["config"]
        if not selected and not config.get("hidden"):
            continue
        replacement = project_workflow_default_recipient(entity, subtype, project)
        if replacement:
            values[code] = [replacement] if config.get("multiple") else replacement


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
