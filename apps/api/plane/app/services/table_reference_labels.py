"""Batch names for references already present in authorized table rows.

This never accepts client-supplied reference IDs. A visible relation exposes its
title in the source row; reading or changing the destination still uses its own
record policy. Project boundaries and destination title-field ACLs still apply.
"""

from uuid import UUID

from plane.db.models import EntityRecord, EntityType, LookupValue, OrganizationRole, OrganizationUnit, State, User
from .entity_records import native_queryset
from .entity_schema import can_field, role_ids, schema_fields, schema_request_cache
from .project_visibility import visible_project_records
from .user_labels import user_label


def identifiers(values):
    result = []
    for value in values:
        try:
            result.append(UUID(str(value)))
        except (ValueError, TypeError, AttributeError):
            continue
    return result


def relation_label_rows(workspace, user, field, request=None):
    """Minimal contextual reference scope; not a destination CRUD permission."""
    cache = schema_request_cache.get()
    key = ("relation-label-scope", str(workspace.pk), str(user.pk), field.get("relation_entity"))
    if cache is not None and key in cache:
        return cache[key]
    target = EntityType.objects.filter(workspace=workspace, code=field.get("relation_entity"), parent__isnull=True).first()
    if target is None:
        return None
    title = schema_fields(target)[1].get(target.title_field)
    if not title or not title["is_active"] or not can_field(title, role_ids(user, workspace)) or any(
        title["config"].get(key) for key in ("secret", "hidden", "visible_if")
    ):
        return None
    rows = (native_queryset(target, user, request) if target.adapter else visible_project_records(
        EntityRecord.objects.filter(workspace=workspace, entity=target), target, user, request,
    ))
    result = target, title, rows
    if cache is not None:
        cache[key] = result
    return result


def reference_labels(workspace, user, fields, records, request=None):
    result = {}
    for code, field in fields.items():
        values = {str(item) for row in records for raw in [row.get(code)]
                  for item in (raw if isinstance(raw, list) else [raw] if raw not in (None, "") else [])}
        if not values:
            continue
        config, kind = field.get("config", {}), field["kind"]
        valid = identifiers(values)
        labels = {}
        if field.get("lookup"):
            choices = LookupValue.objects.filter(category__workspace=workspace, category__code=field["lookup"])
            choices = choices.filter(code__in=values) if config.get("lookup_codes") else choices.filter(pk__in=valid)
            labels = {(row.code if config.get("lookup_codes") else str(row.pk)): {
                "title": row.title, "color": row.color, "inactive": not row.is_active,
            } for row in choices}
        elif config.get("provider") in {"work_states", "project_states"}:
            from .project_visibility import visible_projects
            from plane.db.models import Project

            projects = visible_projects(Project.objects.filter(workspace=workspace), user, workspace)
            labels = {str(row.pk): {"title": row.name, "color": row.color}
                      for row in State.objects.filter(workspace=workspace, project__in=projects, pk__in=valid)}
            if config["provider"] == "work_states":
                labels.update({row.code: {"title": row.title, "color": row.color}
                               for row in LookupValue.objects.filter(category__workspace=workspace,
                                                                     category__code="task-status", code__in=values)})
        elif kind in {"user", "role", "unit"}:
            if kind == "user":
                rows = User.objects.filter(pk__in=valid, member_workspace__workspace=workspace).distinct()
            else:
                model = OrganizationRole if kind == "role" else OrganizationUnit
                rows = model.all_objects.filter(workspace=workspace, pk__in=valid)
            labels = {str(row.pk): {"title": user_label(row) if kind == "user" else row.name if kind == "role" else row.title,
                                    "inactive": not row.is_active} for row in rows}
        elif kind == "relation" and valid:
            scope = relation_label_rows(workspace, user, field, request)
            if scope is None:
                continue
            target, title, rows = scope
            rows = rows.filter(pk__in=valid)
            if target.adapter:
                source = title["binding"].get("source")
                if source:
                    labels = {str(row.pk): {"title": str(getattr(row, source) or "")}
                              for row in rows.only("id", source)}
            else:
                labels = {str(row.pk): {"title": str(row.data.get(target.title_field) or row.number), "inactive": not row.is_active}
                          for row in rows.only("id", "number", "data", "is_active")}
        if labels:
            result[code] = labels
    return result
