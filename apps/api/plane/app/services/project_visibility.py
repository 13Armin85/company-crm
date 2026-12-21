"""Active personal project membership is a mandatory visibility boundary."""

from django.db.models import Exists, OuterRef

from plane.db.models import ProjectMember


def visible_projects(queryset, user, workspace):
    workspace = getattr(workspace, "slug", workspace)
    if not getattr(user, "is_authenticated", False) or not user.is_active:
        return queryset.none()
    memberships = ProjectMember.objects.filter(
        project_id=OuterRef("pk"), is_active=True,
        workspace__slug=workspace, member=user, deleted_at__isnull=True,
        workspace__workspace_member__member=user,
        workspace__workspace_member__is_active=True,
        workspace__workspace_member__deleted_at__isnull=True,
    )
    return queryset.filter(workspace__slug=workspace, deleted_at__isnull=True).filter(Exists(memberships)).distinct()


def project_scoped_rows(queryset, user, workspace):
    """Apply before any administrator, participation, queue or manager grant."""
    from django.db.models import Q
    from plane.db.models import Project

    projects = visible_projects(Project.objects.all(), user, workspace).values("id")
    return queryset.filter(workspace__slug=getattr(workspace, "slug", workspace)).filter(
        Q(project_id__isnull=True) | Q(project_id__in=projects)
    )


def workflow_project_visible(entity, record_id, user):
    """Workflow participation cannot reveal records outside project membership."""
    from plane.db.models import EntityRecord
    from .entity_records import base_native_rows

    if entity.adapter in {"ticket", "task"}:
        return project_scoped_rows(base_native_rows(entity).filter(pk=record_id), user, entity.workspace).exists()
    if not entity.adapter:
        return visible_project_records(
            EntityRecord.objects.filter(entity=entity, pk=record_id), entity, user
        ).exists()
    return True


def visible_project_records(queryset, entity, user, request=None):
    """Apply native project membership to custom pages linked to projects."""
    from django.db.models import Q
    from plane.db.models import EntityRelation, EntityRelationLink, Project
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
