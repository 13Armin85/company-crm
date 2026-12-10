"""Project visibility follows active membership, with a CRM administrator override."""

from django.db.models import Exists, OuterRef

from plane.db.models import ProjectMember
from .task_policy import is_workspace_administrator


def visible_projects(queryset, user, workspace):
    from .access_control import has_permission

    workspace = getattr(workspace, "slug", workspace)

    if is_workspace_administrator(user, workspace) or has_permission(user, workspace, "Issue.ViewAll"):
        return queryset
    memberships = ProjectMember.objects.filter(
        project_id=OuterRef("pk"), is_active=True,
        workspace__slug=workspace,
    )
    from django.db.models import Q
    from .leave_requests import managed_user_ids
    from plane.db.models import Workspace
    workspace_row = Workspace.objects.get(slug=workspace) if isinstance(workspace, str) else workspace
    team = managed_user_ids(user, workspace_row)
    memberships = memberships.filter(Q(member=user) | Q(member_id__in=team))
    return queryset.filter(Q(responsibles=user) | Q(Exists(memberships))).distinct()


def visible_project_records(queryset, entity, user, request=None):
    """Apply native project membership to custom pages linked to projects."""
    from django.db.models import Q
    from plane.db.models import EntityRelation, EntityRelationLink, Project
    from .access_control import has_permission

    if is_workspace_administrator(user, entity.workspace) or has_permission(user, entity.workspace, "Issue.ViewAll", request=request):
        return queryset
    relations = EntityRelation.objects.filter(left_entity__workspace=entity.workspace, right_entity__workspace=entity.workspace).filter(
        Q(left_entity=entity, right_entity__adapter="project") | Q(right_entity=entity, left_entity__adapter="project")
    ).select_related("left_entity")
    allowed = visible_projects(Project.objects.filter(workspace=entity.workspace), user, entity.workspace.slug).values("id")
    for relation in relations:
        child, parent = ("left", "right") if relation.left_entity_id == entity.id else ("right", "left")
        edges = EntityRelationLink.objects.filter(relation=relation)
        queryset = queryset.exclude(id__in=edges.exclude(**{f"{parent}_id__in": allowed}).values(f"{child}_id"))
    # Plain project lookup fields do not own graph edges; their JSON references
    # must obey the same boundary as managed project/subsystem relationships.
    from .entity_schema import schema_fields
    from plane.db.models import EntityType
    project_codes = set(EntityType.objects.filter(workspace=entity.workspace, adapter="project").values_list("code", flat=True))
    _, fields = schema_fields(entity)
    codes = [code for code, field in fields.items() if field["kind"] == "relation" and field.get("relation_entity") in project_codes]
    if codes:
        allowed_ids = [str(identifier) for identifier in allowed.values_list("id", flat=True)]
        for code in codes:
            key = f"data__{code}"
            queryset = queryset.filter(Q(**{f"{key}__isnull": True}) | Q(**{key: None}) | Q(**{key: ""})
                | Q(**{f"{key}__in": allowed_ids}) | Q(**{f"{key}__contained_by": allowed_ids}))
    return queryset


def ensure_administrator_projects(workspace, *, user=None, project=None):
    """Keep administrative membership in existing and newly created projects."""
    from django.db import transaction
    from plane.db.models import Project, ProjectUserProperty, UserOrganizationRole, WorkspaceMember

    admins = UserOrganizationRole.objects.filter(workspace=workspace, is_active=True,
        role__system_key="admin", role__is_active=True, role__deleted_at__isnull=True, user__is_active=True,
        user_id__in=WorkspaceMember.objects.filter(workspace=workspace, is_active=True).values("member_id"))
    if user is not None:
        admins = admins.filter(user=user)
    admin_ids = list(admins.values_list("user_id", flat=True).distinct())
    if not admin_ids:
        return
    projects = Project.objects.filter(workspace=workspace)
    if project is not None:
        projects = projects.filter(pk=project.pk)
    with transaction.atomic():
        for project_row in projects:
            existing = ProjectMember.objects.filter(workspace=workspace, project=project_row, member_id__in=admin_ids)
            existing.update(role=20, is_active=True)
            present = set(existing.values_list("member_id", flat=True))
            ProjectMember.objects.bulk_create([
                ProjectMember(workspace=workspace, project=project_row, member_id=uid, role=20, is_active=True)
                for uid in admin_ids if uid not in present
            ], ignore_conflicts=True)
            for user_id in admin_ids:
                ProjectUserProperty.objects.get_or_create(workspace=workspace, project=project_row, user_id=user_id)
