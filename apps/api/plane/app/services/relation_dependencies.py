"""Contextual, project-scoped references backed by indexed relation edges.

A managed relation field reused in another form is a lookup there, not a new
endpoint of its original relation. Only its owning entities may write edges.
"""

from uuid import UUID

from django.db.models import Q
from rest_framework.exceptions import ValidationError

from plane.db.models import EntityRelation, EntityRelationLink, EntityRecord, FieldDefinition, Issue, Project


def configure_relation_dependencies(entity, fields):
    references = [field for field in fields.values() if field["kind"] == "relation"]
    if not references:
        return
    target_codes = {field.get("relation_entity") for field in references}
    relations = list(EntityRelation.objects.filter(
        left_entity__workspace=entity.workspace, right_entity__workspace=entity.workspace,
    ).filter(
        Q(left_field_id__in=[field["id"] for field in references])
        | Q(right_field_id__in=[field["id"] for field in references])
        | Q(left_entity__code__in=target_codes, right_entity__adapter="project")
        | Q(right_entity__code__in=target_codes, left_entity__adapter="project")
    ).select_related("left_entity", "right_entity"))
    indexed = {str(relation.id): relation for relation in relations}
    project_code = next((code for code, field in fields.items() if field.get("binding", {}).get("source") == "project_id"), "project")
    for field in references:
        config = field["config"]
        managed = indexed.get(str(config.get("relation_id")))
        owns_endpoint = managed and (
            managed.left_entity_id == entity.id and str(managed.left_field_id) == field["id"]
            or managed.right_entity_id == entity.id and str(managed.right_field_id) == field["id"]
        )
        if config.get("relation_id") and not owns_endpoint:
            for key in ("relation_id", "relation_side", "link_fields", "self_relation"):
                config.pop(key, None)
        if entity.adapter not in {"ticket", "task"} or field.get("relation_entity") == "project":
            continue
        scopes = []
        for relation in relations:
            if relation.left_entity.code == field.get("relation_entity") and relation.right_entity.adapter == "project":
                scopes.append((relation, "left"))
            elif relation.right_entity.code == field.get("relation_entity") and relation.left_entity.adapter == "project":
                scopes.append((relation, "right"))
        if not scopes:
            continue
        # All matching edges are unioned, never replaced with an unfiltered fallback.
        config.update(
            depends_on=project_code,
            parent_required=True,
            project_scopes=[{"relation": str(relation.id), "child_side": direction} for relation, direction in scopes],
            empty_message="برای این پروژه زیرسیستمی تعریف نشده است",
        )


def project_scoped_rows(entity, user, field, rows, parent, request=None):
    scopes = field["config"].get("project_scopes")
    if not scopes:
        return rows
    if parent in (None, ""):
        return rows.none()
    try:
        project_id = UUID(str(parent))
    except (ValueError, TypeError, AttributeError):
        raise ValidationError("شناسه پروژه معتبر نیست.")
    from .project_visibility import visible_projects

    projects = visible_projects(Project.objects.filter(workspace=entity.workspace), user, entity.workspace.slug).filter(id=project_id)
    children = Q(pk__in=[])
    for scope in scopes:
        direction = scope["child_side"]
        if direction not in {"left", "right"}:
            raise ValidationError("تعریف وابستگی پروژه معتبر نیست.")
        opposite = "right" if direction == "left" else "left"
        edges = EntityRelationLink.objects.filter(
            relation_id=scope["relation"], deleted_at__isnull=True,
            relation__deleted_at__isnull=True,
            relation__left_entity__workspace=entity.workspace,
            relation__right_entity__workspace=entity.workspace,
            **{f"{opposite}_id": project_id},
            **{f"{opposite}_id__in": projects.values("id")},
        )
        children |= Q(id__in=edges.values(f"{direction}_id"))
    return rows.filter(children)


def validate_work_project_links(entity, relation, direction, current, identifiers):
    """Keep existing work valid when a subsystem is moved or detached later.

    Engine writes already hold the workspace transaction lock, so this check and
    work creation cannot race each other. No record titles or private IDs leak.
    """
    if not current:
        return
    if relation.left_entity.adapter == "project" and not relation.right_entity.adapter:
        parent_side, child_side, child = "left", "right", relation.right_entity
    elif relation.right_entity.adapter == "project" and not relation.left_entity.adapter:
        parent_side, child_side, child = "right", "left", relation.left_entity
    else:
        return
    if direction == child_side:
        changes = [(str(current), identifiers)]
    else:
        removed = relation.links.filter(**{f"{parent_side}_id": current}).exclude(**{f"{child_side}_id__in": identifiers})
        changes = [
            (str(child_id), list(relation.links.filter(**{f"{child_side}_id": child_id}).exclude(
                **{f"{parent_side}_id": current}
            ).values_list(f"{parent_side}_id", flat=True)))
            for child_id in removed.order_by().values_list(f"{child_side}_id", flat=True).distinct()
        ]
    codes = list(FieldDefinition.objects.filter(workspace=entity.workspace, kind="relation", relation_entity=child).values_list("code", flat=True))
    for child_id, projects in changes:
        references = Q(pk__in=[])
        for code in codes:
            references |= Q(data__contains={code: child_id}) | Q(data__contains={code: [child_id]})
        records = EntityRecord.objects.filter(workspace=entity.workspace, entity__adapter__in=("ticket", "task")).filter(references)
        if Issue.objects.filter(workspace=entity.workspace, id__in=records.values("source_id")).exclude(project_id__in=projects).exists():
            raise ValidationError("تغییر پروژه یا جدا کردن زیرسیستم ممکن نیست؛ ابتدا زیرسیستمِ کارهای مرتبط را اصلاح کنید.")


def hydrate_missing_relation_values(entity, fields, values, identifier):
    """Native records can predate their JSON projection; do not erase real edges."""
    missing = {code: field for code, field in fields.items() if field["config"].get("relation_id") and not values.get(code)}
    if not identifier or not missing:
        return
    predicate = Q(pk__in=[])
    for field in missing.values():
        direction = field["config"].get("relation_side")
        if direction in {"left", "right"}:
            predicate |= Q(relation_id=field["config"]["relation_id"], **{f"{direction}_id": identifier})
    edges = list(EntityRelationLink.objects.filter(
        predicate, deleted_at__isnull=True, relation__left_entity__workspace=entity.workspace,
        relation__right_entity__workspace=entity.workspace,
    ).order_by("left_id", "right_id").values("relation_id", "left_id", "right_id"))
    for code, field in missing.items():
        direction = field["config"].get("relation_side")
        if direction not in {"left", "right"}:
            continue
        opposite = "right" if direction == "left" else "left"
        targets = list(dict.fromkeys(str(edge[f"{opposite}_id"]) for edge in edges if str(edge["relation_id"]) == field["config"]["relation_id"]))
        if targets:
            values[code] = targets if field["config"].get("multiple") else targets[0]
