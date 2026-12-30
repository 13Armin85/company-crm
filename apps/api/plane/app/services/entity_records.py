"""One record contract for configured entities and adapters to existing Plane models."""

import json
from datetime import datetime
from uuid import UUID

from django.http import Http404
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied

from .entity_identifiers import allocate_record_number

from plane.db.models import (
    EntityRecord,
    EntityEvent,
    EntityType,
    FieldDefinition,
    FormLayout,
    LookupValue,
    Project,
    ProjectMember,
    Issue,
    State,
    WorkspaceTask,
    UserAbsence,
    User,
    OrganizationRole,
    OrganizationUnit,
    OrganizationUnitMember,
    UserOrganizationRole,
    FileAsset,
    APIActivityLog,
    Workspace,
)
from .access_control import has_permission, can_manage_absence
from .project_visibility import visible_projects
from .task_visibility import visible_issues
from .task_policy import validate_other_assignees, validate_creation_assignees
from .entity_schema import schema_fields, role_ids, can_field, is_ticket_recipient_alias
from .entity_rules import empty, normalize, condition, compute, formula_fields
from .entity_directory import native_value

ADAPTERS = {
    "ticket": Issue,
    "task": WorkspaceTask,
    "project": Project,
    "leave": UserAbsence,
    "user": User,
    "unit": OrganizationUnit,
}


def base_native_rows(entity, include_deleted=False):
    if entity.adapter in {"user", "unit"}:
        from .entity_directory import directory_rows

        return directory_rows(entity)
    model = ADAPTERS[entity.adapter]
    return (model.all_objects if include_deleted else model.objects).filter(workspace=entity.workspace)


def json_value(value):
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


def permission(entity, user, action, request=None):
    from .entity_schema import schema_request_cache

    cache = schema_request_cache.get()
    key = ("record-permission", str(entity.pk), str(user.pk), action)
    if cache is not None and key in cache:
        return cache[key]
    result = _record_permission(entity, user, action, request)
    if cache is not None:
        cache[key] = result
    return result


def _record_permission(entity, user, action, request=None):
    if not entity.adapter:
        from plane.db.models import RolePermission, UserPermissionException, WorkspaceMember

        page = entity.parent or entity
        capability = {"view": "View", "view_all": "View", "create": "Edit", "edit": "Edit", "delete": "Delete"}.get(
            action
        )
        if capability:
            code = f"Page.{page.code}.{capability}"
            configured = (
                RolePermission.objects.filter(
                    permission__workspace=entity.workspace, permission__code=code, permission__is_active=True
                ).exists()
                or UserPermissionException.objects.filter(
                    workspace=entity.workspace, user=user, permission__code=code, is_active=True
                ).exists()
            )
            if configured or has_permission(user, entity.workspace, code, request=request):
                return has_permission(user, entity.workspace, code, request=request)
            if action == "view":
                legacy_code = page.record_permissions.get("view")
                if legacy_code:
                    return has_permission(user, entity.workspace, legacy_code, request=request)
                return (
                    user.is_authenticated
                    and user.is_active
                    and WorkspaceMember.objects.filter(workspace=entity.workspace, member=user, is_active=True).exists()
                )
            if action == "view_all":
                return has_permission(user, entity.workspace, "Page.Record.ViewAll", request=request)
    code = entity.record_permissions.get(action)
    return bool(code and has_permission(user, entity.workspace, code, request=request))


def require_action(entity, user, action, request=None):
    if not permission(entity, user, action, request):
        raise PermissionDenied("مجوز انجام این عملیات روی رکورد را ندارید.")


def field_edit_action(entity, field):
    source = field.get("binding", {}).get("source")
    if entity.adapter in {"task", "ticket"}:
        if source in {"status", "state_id", "work_status"}:
            return "status"
        if source in {"assignee_id", "assignee_ids"} or is_ticket_recipient_alias(entity, field):
            return "assign"
    return "edit"


def edit_grants(entity, user, request=None):
    return {
        "edit": permission(entity, user, "edit", request),
        "assign": entity.adapter in {"task", "ticket"}
        and has_permission(user, entity.workspace, "Issue.Assign", request=request),
        "status": entity.adapter in {"task", "ticket"}
        and has_permission(user, entity.workspace, "Issue.Status.Edit", request=request),
    }


def record_edit_actions(entity, user, native=None, request=None, record_id=None):
    grants = edit_grants(entity, user, request)
    if native is not None and entity.adapter in {"ticket", "task"}:
        grants["assign"] = False
    if entity.view_settings.get("internal_correspondence") is True and native is None:
        from .workflow_engine import actor_role, active_run, instance_for

        instance = instance_for(entity, record_id, active_only=True) if record_id else None
        if record_id:
            signed = EntityEvent.objects.filter(
                entity=entity, record_id=record_id, event_type="correspondence.signed"
            ).exists()
            if signed:
                grants["edit"] = bool(instance and actor_role(user, active_run(instance), entity.workspace))
            else:
                owner_id = (
                    EntityRecord.objects.filter(entity=entity, id=record_id)
                    .values_list("created_by_id", flat=True)
                    .first()
                )
                grants["edit"] = bool(grants["edit"] and owner_id == user.id)
    if native is not None and entity.adapter == "ticket":
        from .ticket_core import is_owner

        if not is_owner(native, user, request):
            # Ticket 5, decision 6: approvers / referral participants are read-only.
            return {"edit": False, "assign": False, "status": False}
    if native is not None and entity.adapter == "leave":
        grants["edit"] = grants["edit"] and can_manage_absence(
            user, native.user, entity.workspace, "Absence.Edit", request=request
        )
    if grants["edit"] or native is None or entity.adapter not in {"task", "ticket"}:
        return grants
    from .ticket_core import ticket_assigned_to

    grants["status"] = grants["status"] and ticket_assigned_to(native, user)
    return grants


def native_queryset(entity, user, request=None):
    rows = base_native_rows(entity)
    if entity.adapter in {"user", "unit"}:
        return rows
    if entity.adapter == "project":
        return visible_projects(rows, user, entity.workspace.slug)
    if entity.adapter in {"ticket", "task"}:
        return visible_issues(rows, user, entity.workspace.slug, request=request)
    if not permission(entity, user, "view_all", request):
        if entity.adapter == "task":
            rows = rows.filter(Q(assignee=user) | Q(created_by=user))
        else:
            manageable = [
                u.id
                for u in User.objects.filter(
                    member_workspace__workspace=entity.workspace,
                    member_workspace__is_active=True,
                    member_workspace__deleted_at__isnull=True,
                )
                if u.id == user.id or can_manage_absence(user, u, entity.workspace, "Absence.View", request=request)
            ]
            rows = rows.filter(user_id__in=manageable)
    return rows


def record_queryset(entity, user, request=None):
    rows = EntityRecord.objects.filter(entity=entity, workspace=entity.workspace)
    if entity.adapter:
        return rows.filter(source_id__in=native_queryset(entity, user, request).values("id"))
    from .project_visibility import visible_project_records
    from .task_policy import is_workspace_administrator

    rows = visible_project_records(rows, entity, user, request)
    if entity.view_settings.get("internal_correspondence") is True:
        from .leave_requests import managed_user_ids
        from plane.db.models import WorkflowDecision, WorkflowStepRun
        from .workflow_engine import delegation_context
        from django.db.models import Q

        delegates = [entry["manager_id"] for entry in delegation_context(entity.workspace).values()
                     if entry["user_id"] == user.id]
        runs = WorkflowStepRun.objects.filter(instance__entity=entity).filter(
            Q(assignee=user) | Q(candidate_ids__contains=[str(user.id)])
            | Q(assignee_id__in=delegates, status=WorkflowStepRun.Status.ACTIVE)
        )
        decisions = WorkflowDecision.objects.filter(instance__entity=entity, actor=user)
        return rows.filter(Q(created_by=user) | Q(created_by_id__in=managed_user_ids(user, entity.workspace, request))
                           | Q(id__in=runs.values("instance__record_id"))
                           | Q(id__in=decisions.values("instance__record_id")))
    if is_workspace_administrator(user, entity.workspace):
        return rows
    if not permission(entity, user, "view_all", request):
        rows = rows.filter(created_by=user)
    return rows


def get_record(entity, user, identifier, request=None, lock=False):
    require_action(entity, user, "view", request)
    if entity.adapter:
        try:
            native = get_object_or_404(native_queryset(entity, user, request), id=identifier)
        except Http404:
            native = _workflow_read(entity, user, identifier, request, lock)
            if native is None:
                raise
            native = get_object_or_404(base_native_rows(entity), id=identifier)
        row = EntityRecord.objects.filter(entity=entity, source_id=native.id).first()
    else:
        rows = record_queryset(entity, user, request)
        if lock:
            rows = rows.select_for_update()
        try:
            row = get_object_or_404(rows, id=identifier)
        except Http404:
            if _workflow_read(entity, user, identifier, request, lock) is None and not _correspondence_step_edit(
                entity, user, identifier, lock
            ):
                raise
            row = get_object_or_404(
                EntityRecord.objects.filter(entity=entity, workspace=entity.workspace),
                id=identifier,
            )
        native = None
    return row, native


def _correspondence_step_edit(entity, user, identifier, lock):
    if not lock or entity.view_settings.get("internal_correspondence") is not True:
        return False
    from .workflow_engine import actor_role, active_run, instance_for

    instance = instance_for(entity, identifier, active_only=True)
    return bool(instance and actor_role(user, active_run(instance), entity.workspace))


def _workflow_read(entity, user, identifier, request, lock):
    """Read-only access for people taking part in the record's workflow.

    Never used for writes: every save/delete path loads the record with
    ``lock=True`` and therefore keeps the record's normal visibility rules.
    """
    if lock:
        return None
    from .workflow_engine import is_participant

    return True if is_participant(entity, identifier, user, request) else None


def all_values(entity, row=None, native=None, subtype=None):
    version = row.form_version if row and entity.view_settings.get("internal_correspondence") is True else None
    _, fields = schema_fields(entity, subtype or (row.subtype if row else None), version=version)
    values = dict(row.data) if row else {}
    if native:
        for code, field in fields.items():
            source = field["binding"].get("source")
            if source:
                values[code] = (
                    list(
                        map(
                            str,
                            native.issue_assignee.filter(deleted_at__isnull=True)
                            .order_by("created_at", "id")
                            .values_list("assignee_id", flat=True),
                        )
                    )
                    if source == "assignee_ids"
                    else json_value(native_value(entity, native, source))
                )
            elif is_ticket_recipient_alias(entity, field):
                assignees = list(
                    native.issue_assignee.filter(deleted_at__isnull=True)
                    .order_by("created_at", "id")
                    .values_list("assignee_id", flat=True)
                )
                values[code] = str(assignees[0]) if assignees else None
    from .relation_dependencies import hydrate_missing_relation_values

    hydrate_missing_relation_values(entity, fields, values, native.id if native else row.id if row else None)
    return values


def record_payload(
    entity, user, row=None, native=None, request=None, include_form_hidden=False, contextual_labels=False
):
    subtype = row.subtype if row else None
    values = all_values(entity, row, native)
    version = row.form_version if row and entity.view_settings.get("internal_correspondence") is True else None
    _, fields = schema_fields(entity, subtype, version=version)
    values = compute(fields, values, strict=False)
    from .entity_lookups import lookup_allowed

    fields = {code: field for code, field in fields.items() if lookup_allowed(entity, user, field, request)}
    lookup_fields = [code for code, field in fields.items() if field["config"].get("relation_lookup")]
    if row and lookup_fields:
        from .entity_query import EntityQuery

        query = EntityQuery(entity, user, request, subtype)
        query.rows = query.rows.filter(id=row.id)
        query.prepare(
            {
                "version": 1,
                "columns": [{"field": code, "width": 180} for code in lookup_fields],
            }
        )
        records = query.execute(1, 1)["results"]
        if records:
            values.update(records[0]["values"])
    roles = role_ids(user, entity.workspace)
    actions = record_edit_actions(entity, user, native, request, row.id if row else None)
    readable = {
        code
        for code, f in fields.items()
        if can_field(f, roles)
        and (include_form_hidden or not f["config"].get("hidden"))
        and not f["config"].get("secret")
        and condition(f["config"].get("visible_if"), values, fields)
    }
    permitted = {}
    for code, field in fields.items():
        config = field["config"]
        if (
            code not in readable
            or (config.get("hidden") and not include_form_hidden)
            or not condition(config.get("visible_if"), values, fields)
        ):
            continue
        if config.get("formula") and not formula_fields(config["formula"]).issubset(readable):
            continue
        if field["binding"].get("stage") and field["binding"]["stage"] != str(
            values.get("task_status") or values.get("ticket_state") or ""
        ):
            continue
        value = values.get(code)
        if field["kind"] == "relation" and value:
            target = (
                None
                if contextual_labels
                else EntityType.objects.filter(workspace=entity.workspace, code=field["relation_entity"]).first()
            )
            identifiers = value if isinstance(value, list) else [value]
            allowed = set()
            if contextual_labels:
                from .table_reference_labels import relation_label_rows

                scope = relation_label_rows(entity.workspace, user, field, request)
                if scope is not None:
                    allowed = set(map(str, scope[2].filter(id__in=identifiers).values_list("id", flat=True)))
            elif target and field["config"].get("reference_scope") == "workspace":
                from .relation_choices import reference_rows

                try:
                    targets = reference_rows(target, user, field, request)
                    allowed = set(map(str, targets.filter(id__in=identifiers).values_list("id", flat=True)))
                except PermissionDenied:
                    pass
            elif target and permission(target, user, "view", request):
                targets = (
                    native_queryset(target, user, request) if target.adapter else record_queryset(target, user, request)
                )
                allowed = set(
                    map(
                        str,
                        targets.filter(id__in=identifiers).values_list("id", flat=True),
                    )
                )
            value = (
                [item for item in identifiers if item in allowed]
                if isinstance(value, list)
                else value
                if value in allowed
                else None
            )
        permitted[code] = value
    identifier = str(native.id if native else row.id)
    title = permitted.get(entity.title_field)
    if not isinstance(title, str) or not title:
        title = "رکورد"
    number = (
        row.number
        if row
        else (native.identifier if entity.adapter == "project" else str(getattr(native, "sequence_id", "")))
    )
    signed_correspondence = bool(
        row
        and entity.view_settings.get("internal_correspondence") is True
        and EntityEvent.objects.filter(entity=entity, record_id=row.id, event_type="correspondence.signed").exists()
    )
    return {
        "id": identifier,
        "entity": entity.code,
        "subtype": subtype.code if subtype else None,
        "title": title,
        "number": number,
        "values": permitted,
        "revision": native.revision
        if native is not None and entity.adapter in {"ticket", "task"}
        else (row.revision if row else 0),
        "is_active": row.is_active if row else True,
        "created_at": json_value((native or row).created_at),
        "updated_at": json_value((native or row).updated_at),
        "can_edit": any(
            code in permitted
            and can_field(field, roles, edit=True)
            and not field["config"].get("readonly")
            and field["kind"] != "computed"
            and actions[field_edit_action(entity, field)]
            for code, field in fields.items()
        ),
        "relation_data": relation_link_data(entity, fields, permitted, identifier),
        "can_deactivate": actions["edit"] and not signed_correspondence,
        "can_delete": permission(entity, user, "delete", request) and not signed_correspondence,
        "native_url": (f"/projects/{identifier}" if entity.adapter == "project" else None),
    }


def relation_link_data(entity, fields, permitted, identifier):
    """Link data of permitted relation values, for relations that define link fields."""
    from plane.db.models import EntityRelation

    result = {}
    ids = {
        field["config"]["relation_id"]: code
        for code, field in fields.items()
        if field["kind"] == "relation" and field["config"].get("relation_id") and code in permitted
    }
    if not ids:
        return result
    for relation in EntityRelation.objects.filter(id__in=list(ids)).select_related("left_field"):
        if not relation.link_fields:
            continue
        code = ids[str(relation.id)]
        direction = "left" if relation.left_field.code == code else "right"
        opposite = "right" if direction == "left" else "left"
        value = permitted.get(code)
        allowed = set(value if isinstance(value, list) else [value] if value else [])
        result[code] = [
            {"id": str(target), "data": data or {}}
            for target, data in relation.links.filter(**{f"{direction}_id": identifier})
            .order_by("created_at", "id")
            .values_list(f"{opposite}_id", "data")
            if str(target) in allowed
        ]
    return result


def emit(
    entity,
    actor,
    event_type,
    record_id=None,
    field="",
    before=None,
    after=None,
    metadata=None,
):
    """Persist event and its audit receipt in the caller's transaction; no external side effects."""
    from .ticket_batch_context import ticket_write_metadata

    context = ticket_write_metadata.get() or {"source": "system"}
    metadata = {
        **context,
        "actor_type": "user" if actor else "system",
        "correlation_id": context.get("request_id") or context.get("job_run_id") or str(record_id or entity.pk),
        **(metadata or {}),
    }
    event = EntityEvent(
        workspace=entity.workspace,
        entity=entity,
        record_id=record_id,
        event_type=event_type,
        field=field,
        before=json_value(before),
        after=json_value(after),
        metadata=metadata or {},
        created_by_id=actor.id,
    )
    event.save(created_by_id=actor.id)
    APIActivityLog.objects.create(
        token_identifier=f"crm:{entity.workspace_id}:{actor.id}",
        path="/engine/",
        method="EVENT",
        response_code=200,
        body=json.dumps(
            {
                "action": event_type,
                "event_id": str(event.id),
                "entity": entity.code,
                "object_id": str(record_id or entity.id),
            }
        ),
        created_by_id=actor.id,
    )
    return event


def emit_definition(workspace, actor, event_type, row, before=None, after=None):
    event = EntityEvent(
        workspace=workspace,
        event_type=event_type,
        before=json_value(before),
        after=json_value(after),
        metadata={
            "definition_type": row._meta.model_name,
            "definition_id": str(row.id),
        },
    )
    event.save(created_by_id=actor.id)
    APIActivityLog.objects.create(
        token_identifier=f"crm:{workspace.id}:{actor.id}",
        path="/engine/",
        method="EVENT",
        response_code=200,
        body=json.dumps({"action": event_type, "event_id": str(event.id), "object_id": str(row.id)}),
        created_by_id=actor.id,
    )
    return event


def default_value(field, user, entity=None):
    if field.get("code") == "ticket_call_date" and getattr(entity, "adapter", None) == "ticket":
        from .work_calendar import calendar_zone

        return timezone.localdate(timezone=calendar_zone(entity.workspace)).isoformat()
    config = field["config"]
    dynamic = config.get("default_dynamic")
    if isinstance(config.get("default"), dict) and "dynamic" in config["default"]:
        dynamic = config["default"]["dynamic"]
    if dynamic == "today":
        if field["kind"] == "datetime":
            return timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
        if field["kind"] == "date_range":
            return {
                "start": timezone.localdate().isoformat(),
                "end": timezone.localdate().isoformat(),
            }
        return timezone.localdate().isoformat()
    if dynamic == "now":
        return timezone.now().isoformat()
    if dynamic == "current_user":
        return [str(user.id)] if config.get("multiple") else str(user.id)
    if dynamic == "profile_name":
        return user.display_name or user.username or user.email
    if dynamic == "profile_unit":
        unit = (
            OrganizationUnitMember.objects.filter(
                user=user,
                unit__workspace=user._engine_workspace,
                unit__is_active=True,
                unit__deleted_at__isnull=True,
                is_active=True,
                deleted_at__isnull=True,
            )
            .select_related("unit")
            .order_by("unit__title")
            .first()
        )
        return unit.unit.title if unit else None
    if dynamic == "profile_role":
        roles = (
            UserOrganizationRole.objects.filter(
                user=user,
                workspace=user._engine_workspace,
                is_active=True,
                role__is_active=True,
                role__deleted_at__isnull=True,
                deleted_at__isnull=True,
            )
            .select_related("role")
            .order_by("role__name")
        )
        role = roles.filter(Q(role__system_key__isnull=True) | Q(role__system_key="")).first() or roles.first()
        return role.role.name if role else None
    if "default" in config:
        return config["default"]
    # Unified ticket status is a provider, so it has no direct lookup FK.
    if config.get("provider") == "work_states":
        workspace = entity.workspace if entity is not None else user._engine_workspace
        option = LookupValue.objects.filter(
            category__workspace=workspace,
            category__code="task-status",
            category__is_active=True,
            is_default=True,
            is_active=True,
        ).first()
        if option:
            return option.code
        return (
            "todo"
            if LookupValue.objects.filter(
                category__workspace=workspace,
                category__code="task-status",
                category__is_active=True,
                code="todo",
                is_active=True,
            ).exists()
            else None
        )
    if field.get("lookup"):
        option = LookupValue.objects.filter(
            category__workspace=user._engine_workspace,
            category__code=field["lookup"],
            is_default=True,
            is_active=True,
        ).first()
        if option:
            return option.code if config.get("lookup_codes") else str(option.id)
    return None


def validate_reference(entity, user, field, value, values, old_value=None, request=None, *, native=None, fields=None):
    if empty(value):
        return
    if value == old_value and not field["config"].get("depends_on"):
        return  # Preserve historical references without granting permission to select them anew.
    kind, config = field["kind"], field["config"]
    many = isinstance(value, list)
    identifiers = value if many else [value]
    if kind in {"select", "multi_select"}:
        if config.get("provider") in {"project_states", "work_states"}:
            dependency = config.get("depends_on", "project")
            project = values.get(dependency)
            if (
                entity.adapter in {"ticket", "task"}
                and fields is not None
                and field["binding"].get("source") == "work_status"
                and fields.get(dependency, {}).get("binding", {}).get("source") != "project_id"
            ):
                # An administrative context lookup does not attach native work
                # to a project. Its status keeps the native record's scope.
                project = getattr(native, "project_id", None)
            # Removing the project input does not detach an existing ticket.
            # Only absent dependencies inherit native scope; explicit form values win.
            if dependency not in values and entity.adapter in {"ticket", "task"}:
                project = getattr(native, "project_id", None)
            if not project and config.get("provider") == "work_states":
                if not LookupValue.objects.filter(
                    category__workspace=entity.workspace,
                    category__code="task-status",
                    code=value,
                    is_active=True,
                ).exists():
                    raise ValidationError("وضعیت انتخاب‌شده در فهرست وضعیت کارها فعال نیست.")
                return
            projects = visible_projects(
                Project.objects.filter(workspace=entity.workspace),
                user,
                entity.workspace.slug,
            )
            if (
                not projects.filter(id=project).exists()
                or not State.objects.filter(project_id=project, id=value).exists()
            ):
                raise ValidationError("وضعیت باید متعلق به پروژه مجاز انتخاب‌شده باشد.")
            return
        options = LookupValue.objects.filter(category__workspace=entity.workspace, category__code=field["lookup"])
        options = (
            options.filter(code__in=identifiers) if config.get("lookup_codes") else options.filter(id__in=identifiers)
        )
        options = list(options.select_related("category"))
        if len(options) != len(identifiers):
            raise ValidationError("مقدار انتخابی در این لیست وجود ندارد.")
        old = old_value if isinstance(old_value, list) else [old_value]
        for option in options:
            key = option.code if config.get("lookup_codes") else str(option.id)
            if (not option.is_active or not option.category.is_active) and key not in old:
                raise ValidationError("مقدار غیرفعال برای انتخاب جدید مجاز نیست.")
            if config.get("depends_on"):
                parent = values.get(config["depends_on"])
                parent_field = FieldDefinition.objects.filter(
                    workspace=entity.workspace, code=config["depends_on"]
                ).first()
                if parent_field and parent_field.config.get("lookup_codes"):
                    parent = (
                        LookupValue.objects.filter(category_id=parent_field.lookup_id, code=parent)
                        .values_list("id", flat=True)
                        .first()
                    )
                if option.parent_id and str(option.parent_id) != str(parent):
                    raise ValidationError("مقدار انتخابی با والد این لیست سازگار نیست.")
    elif kind in {"user", "unit", "role", "relation", "file"}:
        try:
            for identifier in identifiers:
                UUID(str(identifier))
        except (TypeError, ValueError):
            raise ValidationError("شناسه انتخاب معتبر نیست.")
        if kind == "relation":
            target = get_object_or_404(
                EntityType,
                workspace=entity.workspace,
                code=field["relation_entity"],
                parent__isnull=True,
            )
            from .relation_choices import reference_rows

            rows = reference_rows(target, user, field, request)
            from .relation_dependencies import project_scoped_rows

            rows = project_scoped_rows(entity, user, field, rows, values.get(config.get("depends_on")), request)
            if config.get("project_scopes") and not target.adapter:
                previous = old_value if isinstance(old_value, list) else [old_value] if old_value else []
                rows = rows.filter(Q(is_active=True) | Q(id__in=previous))
        elif kind == "user":
            rows = User.objects.filter(
                is_active=True,
                member_workspace__workspace=entity.workspace,
                member_workspace__is_active=True,
                member_workspace__deleted_at__isnull=True,
            )
        elif kind == "unit":
            rows = OrganizationUnit.objects.filter(workspace=entity.workspace, is_active=True)
        elif kind == "role":
            rows = OrganizationRole.objects.filter(workspace=entity.workspace, is_active=True)
        else:
            defaults = config.get("default") if isinstance(config.get("default"), list) else []
            normal = FileAsset.objects.filter(
                workspace=entity.workspace,
                is_uploaded=True,
                entity_type="CRM_FIELD",
                attributes__field=field["code"],
                attributes__entity=entity.code,
            )
            normal = normal.filter(
                Q(user=user, entity_identifier="") | Q(entity_identifier=str(getattr(request, "_engine_record_id", "")))
            )
            rows = FileAsset.objects.filter(
                Q(id__in=normal.values("id"))
                | Q(
                    workspace=entity.workspace,
                    entity_type="CRM_FIELD_DEFAULT",
                    attributes__field=field["code"],
                    id__in=defaults,
                    is_uploaded=True,
                )
            )
        if rows.filter(id__in=identifiers).distinct().count() != len(identifiers):
            raise ValidationError(
                "زیرسیستم انتخاب‌شده به پروژه انتخاب‌شده تعلق ندارد یا در دسترس نیست."
                if config.get("project_scopes")
                else "انتخاب متعلق به این فضای کاری یا دامنه مجاز شما نیست."
            )
        if kind == "file":
            from .entity_files import validate_file

            for asset in rows.filter(id__in=identifiers):
                validate_file(config, asset.attributes.get("name", asset.asset.name), asset.size)


def validate_values(
    entity,
    user,
    submitted,
    old=None,
    subtype=None,
    creating=True,
    request=None,
    stage="",
    form_version=None,
    *,
    native=None,
    table=False,
):
    if not isinstance(submitted, dict) or len(submitted) > 300:
        raise ValidationError("مقادیر فرم باید یک شیء با حداکثر سیصد فیلد باشند.")
    _, fields = schema_fields(entity, subtype, version=form_version)
    from .entity_schema import table_field
    unknown = set(submitted) - set(fields)
    if unknown:
        raise ValidationError({code: "این فیلد به فرم منتشرشده متصل نیست." for code in unknown})
    roles, values, old = role_ids(user, entity.workspace), dict(old or {}), old or {}
    user._engine_workspace = entity.workspace
    if creating:
        for code, field in fields.items():
            if (
                field["is_active"]
                and not field["hidden_from_form"]
                and not field["config"].get("hidden")
                and code not in submitted
                and field["kind"] != "computed"
            ):
                default = default_value(field, user, entity)
                default_field = (
                    {**field, "kind": "multi_select"}
                    if field["kind"] in {"user", "unit", "role"} and field["config"].get("multiple")
                    else field
                )
                values[code] = normalize(default_field, default)
    for code, value in submitted.items():
        field, config = fields[code], fields[code]["config"]
        if not creating and value == old.get(code):
            continue
        if (
            not creating and entity.adapter in {"ticket", "task"}
            and field["binding"].get("source") in {"start_date", "target_date"}
        ):
            raise PermissionDenied({code: "مهلت انجام را فقط از باکس مهلت انجام تغییر دهید."})
        if not creating and config.get("secret"):
            raise PermissionDenied({code: "برای تغییر رمز عبور از عملیات اختصاصی تغییر رمز استفاده کنید."})
        if table and not table_field(field):
            raise PermissionDenied({code: "این فیلد در جدول قابل ویرایش نیست."})
        if field["hidden_from_form"] and not table:
            raise PermissionDenied({code: "این فیلد از فرم مخفی شده و مقدار جدید نمی‌پذیرد."})
        if not can_field(field, roles, edit=True) or config.get("readonly") or field["kind"] == "computed":
            raise PermissionDenied({code: "اجازه ویرایش این فیلد را ندارید."})
        if not field["is_active"] and value != old.get(code):
            raise ValidationError({code: "فیلد غیرفعال قابل تغییر نیست."})
        initial_project = (
            entity.adapter == "ticket" and field["binding"].get("source") == "project_id" and empty(old.get(code))
        )
        if not creating and config.get("editable_after_create") is False and not initial_project:
            raise ValidationError({code: "این فیلد پس از ثبت اولیه قابل تغییر نیست."})
        try:
            normalized_field = field
            if field["kind"] in {"user", "unit", "role"} and config.get("multiple"):
                normalized_field = {**field, "kind": "multi_select"}
            values[code] = normalize(normalized_field, value)
        except ValidationError as exc:
            raise ValidationError({code: exc.detail})
    if entity.adapter == "ticket" and (
        creating
        or any(
            field["binding"].get("source") == "project_id" and empty(old.get(code)) and not empty(values.get(code))
            for code, field in fields.items()
        )
    ):
        project_code = next(
            (key for key, field in fields.items() if field["binding"].get("source") == "project_id"),
            None,
        )
        try:
            project_id = UUID(str(values.get(project_code))) if project_code else None
        except (ValueError, TypeError):
            project_id = None
        project = Project.objects.filter(workspace=entity.workspace, id=project_id).first() if project_id else None
        if project:
            if creating:
                from .project_assignment import reconcile_project_recipient_defaults

                reconcile_project_recipient_defaults(entity, subtype, project, user, fields, values, submitted)
            for code, field in fields.items():
                # Designer defaults use workspace status codes; project tickets store State IDs.
                # Resolve the code inside this project before validating the reference.
                if creating and field["binding"].get("source") == "work_status":
                    selected = values.get(code)
                    if isinstance(selected, str):
                        configured = LookupValue.objects.filter(
                            category__workspace=entity.workspace,
                            category__code="task-status",
                            code=selected,
                            is_active=True,
                        ).first()
                        if configured:
                            from plane.utils.work_statuses import state_status_code

                            matching = next(
                                (
                                    state
                                    for state in State.objects.filter(project=project)
                                    if state_status_code(state) == configured.code
                                ),
                                None,
                            )
                            if matching:
                                values[code] = str(matching.id)
                if (
                    not creating
                    and empty(old.get(project_code))
                    and field["binding"].get("source") == "work_status"
                    and (empty(values.get(code)) or values.get(code) == old.get(code))
                ):
                    from plane.utils.work_statuses import WORK_STATUSES

                    title = next((title for status, title, _ in WORK_STATUSES if status == old.get(code)), None)
                    matching = State.objects.filter(project=project, name=title).first() if title else None
                    if matching:
                        values[code] = str(matching.id)
                if field["binding"].get("source") in {
                    "state_id",
                    "work_status",
                } and empty(values.get(code)):
                    state = (
                        State.objects.filter(project=project, default=True).first()
                        or State.objects.filter(project=project).first()
                    )
                    values[code] = str(state.id) if state else None

        else:
            for code, field in fields.items():
                if field["binding"].get("source") == "work_status" and empty(values.get(code)):
                    state = (
                        LookupValue.objects.filter(
                            category__workspace=entity.workspace,
                            category__code="task-status",
                            is_active=True,
                        )
                        .order_by("-is_default", "position", "id")
                        .first()
                    )
                    values[code] = state.code if state else None
    values = compute(fields, values)
    for code, field in fields.items():
        config, value = field["config"], values.get(code)
        current_stage = stage or str(values.get("task_status") or values.get("ticket_state") or "")
        hidden = (
            (not table or not table_field(field)) and (config.get("hidden", False) or field["hidden_from_form"])
            or config.get("secret")
            and (not creating or bool(request and getattr(request, "_engine_invite_existing", False)))
            or not condition(config.get("visible_if"), values, fields)
            or field["binding"].get("stage")
            and field["binding"]["stage"] != current_stage
        )
        if code in submitted and hidden and values.get(code) != old.get(code):
            raise PermissionDenied({code: "این فیلد در وضعیت فعلی فرم قابل ویرایش نیست."})
        if not field["is_active"]:
            continue
        required = not config.get("readonly") and (config.get("required", False) or bool(
            config.get("required_if") and condition(config["required_if"], values, fields)
        ))
        if required and not hidden and empty(value) and (creating or not empty(old.get(code))):
            if can_field(field, roles):
                raise ValidationError({code: "تکمیل این فیلد الزامی است."})
            raise ValidationError("یک فیلد الزامی خارج از دسترسی شماست؛ تنظیمات فرم باید توسط مدیر اصلاح شود.")
        # A partial status update must not re-select an unchanged relation the
        # actor cannot browse. Recheck dependent references when their parent
        # changes, so changing a project still validates its subsystem.
        unchanged_reference = (
            not creating
            and code not in submitted
            and value == old.get(code)
            and (hidden or field["kind"] in {"relation", "select", "multi_select", "user", "unit", "role", "file"})
            and (not config.get("depends_on") or values.get(config["depends_on"]) == old.get(config["depends_on"]))
        )
        if not empty(value) and not unchanged_reference:
            try:
                validate_reference(
                    entity, user, field, value, values, old.get(code), request, native=native, fields=fields
                )
            except (ValueError, DjangoValidationError):
                raise ValidationError({code: "شناسه یا مقدار انتخابی معتبر نیست."})
            except ValidationError as exc:
                raise ValidationError({code: exc.detail})
    from .entity_uniqueness import check_unique

    warnings = check_unique(entity, user, values, old, fields, creating, request)
    from .entity_relations import validate_relation_values

    validate_relation_values(entity, user, values, old, fields, creating, request)
    if request is not None:
        request._engine_unique_warnings = warnings
    return values, fields


def save_native(
    entity,
    user,
    values,
    fields,
    native=None,
    request=None,
    subtype=None,
    routing_rule=None,
    target_duration=None,
):
    adapter = entity.adapter
    data = {
        field["binding"]["source"]: values.get(code) for code, field in fields.items() if field["binding"].get("source")
    }
    if target_duration is not None:
        from .ticket_duration import target_duration_minutes
        from .shared_calendar import active

        data["target_minutes"] = target_duration_minutes(target_duration, entity.workspace, user)
        data["target_calendar"] = {
            "mode": "working" if active(entity.workspace, timezone.now()) else "elapsed",
            "duration_spec": target_duration,
        }
    if adapter in {"user", "unit"}:
        from .entity_directory import save_directory

        if native and request:
            submitted = request.data.get("values", {})
            data = {
                field["binding"]["source"]: values.get(code)
                for code, field in fields.items()
                if code in submitted and field["binding"].get("source")
            }
        return save_directory(entity, user, data, native, request)
    from django.db import models

    for name, value in list(data.items()):
        model_field = next(
            (item for item in ADAPTERS[adapter]._meta.fields if item.attname == name),
            None,
        )
        if value is None and model_field is not None and not model_field.null:
            if isinstance(model_field, (models.CharField, models.TextField)) and model_field.blank:
                data[name] = ""
            elif model_field.has_default():
                data[name] = model_field.get_default()
    creating = native is None
    if adapter == "ticket":
        if creating:
            data["assignee_ids"] = data.get("assignee_ids") or []
        if not any(field["binding"].get("source") == "assignee_ids" for field in fields.values()):
            alias = fields.get("assignee")
            if alias and is_ticket_recipient_alias(entity, alias):
                selected = values.get("assignee")
                current = (
                    native.issue_assignee.filter(deleted_at__isnull=True)
                    .order_by("created_at", "id")
                    .values_list("assignee_id", flat=True)
                    .first()
                    if native
                    else None
                )
                if creating or str(selected or "") != str(current or ""):
                    data["assignee_ids"] = selected if isinstance(selected, list) else [selected] if selected else []
        if "work_status" in data:
            selected_status = data.pop("work_status")
            if data.get("project_id") or native and native.project_id:
                data["state_id"] = selected_status
            else:
                data["status"] = selected_status or "todo"
    if adapter in {"ticket", "task"}:
        previous_recipients = (
            list(
                map(
                    str,
                    native.issue_assignee.filter(deleted_at__isnull=True).values_list("assignee_id", flat=True),
                )
            )
            if native and adapter == "ticket"
            else [str(native.assignee_id)]
            if native
            else []
        )
        recipients = data.get(
            "assignee_ids",
            previous_recipients
            if native and adapter == "ticket"
            else [data.get("assignee_id")]
            if data.get("assignee_id")
            else [],
        )
        if not creating and sorted(map(str, recipients)) != sorted(map(str, previous_recipients)):
            raise PermissionDenied("تغییر گیرنده فقط از طریق ارجاع تیکت مجاز است.")
        if creating or sorted(recipients) != sorted(previous_recipients):
            validate_other_assignees(user, entity.workspace.slug, recipients)
            if not creating and not has_permission(user, entity.workspace, "Issue.Assign", request=request):
                raise PermissionDenied("مجوز تغییر مسئول را ندارید.")
            if not creating and adapter == "ticket" and native.project_id:
                from .project_assignment import validate_project_transfer

                validate_project_transfer(entity.workspace.slug, native.project_id, recipients)
        status_key = (
            "state_id" if adapter == "ticket" and (data.get("project_id") or native and native.project_id) else "status"
        )
        if (
            not creating
            and status_key in data
            and str(data.get(status_key) or "") != str(getattr(native, status_key) or "")
            and not has_permission(user, entity.workspace, "Issue.Status.Edit", request=request)
        ):
            raise PermissionDenied("مجوز تغییر وضعیت را ندارید.")
        if creating:
            validate_creation_assignees(
                user,
                entity.workspace.slug,
                {
                    **data,
                    **({"routing_rule_id": str(getattr(routing_rule, "id", "auto"))} if routing_rule else {}),
                },
                project_id=data.get("project_id"),
                assignee_field="assignee_ids" if adapter == "ticket" else "assignee_id",
                allow_routing=routing_rule is not None,
                require_recipient=False,
                request=request,
            )
    if adapter == "project":
        from plane.app.serializers.project import ProjectSerializer
        from plane.db.models import State, DEFAULT_STATES

        serializer = ProjectSerializer(
            native,
            data=data,
            partial=not creating,
            context={"workspace_id": entity.workspace_id},
        )
        serializer.is_valid(raise_exception=True)
        native = serializer.save()
        if creating:
            ProjectMember.objects.create(project=native, workspace=entity.workspace, member=user, role=20)
            State.objects.bulk_create(
                [State(project=native, workspace=entity.workspace, **state) for state in DEFAULT_STATES]
            )
    elif adapter == "ticket":
        from plane.app.serializers.issue import (
            IssueCreateSerializer,
            IssueDetailSerializer,
        )
        from .entity_issue_types import native_type_for_subtype
        from .crm_notifications import task_snapshot

        previous_task = task_snapshot(native) if native and not native.project_id else None

        if subtype:
            data["type"] = str(native_type_for_subtype(subtype).id)
        previous_json = json.dumps(IssueDetailSerializer(native).data, cls=DjangoJSONEncoder) if native else None

        project_id = data.pop("project_id", None) or (native.project_id if native else None)
        project = (
            get_object_or_404(
                visible_projects(
                    Project.objects.filter(workspace=entity.workspace),
                    user,
                    entity.workspace.slug,
                ),
                id=project_id,
            )
            if project_id
            else None
        )
        if native and native.project_id is not None and str(native.project_id) != str(project_id):
            raise ValidationError("انتقال تیکت به پروژه دیگر از این فرم مجاز نیست.")
        attaching_project = native is not None and native.project_id is None and project is not None
        from .entity_issue_types import SUPPORT_TICKET_CODE

        if creating and subtype and subtype.code == SUPPORT_TICKET_CODE and not routing_rule and not data.get("assignee_ids"):
            from .workflow_engine import definition_for, published_version, start_step

            definition = definition_for(entity, subtype, project_id=project.pk if project else None)
            rule = (start_step(published_version(definition).graph).get("assignee") or {}) if definition else {}
            if not definition or rule.get("type") == "subject":
                data["assignee_ids"] = [user.pk]
        assignees = data.get("assignee_ids")
        if assignees is None:
            assignees = list(native.issue_assignee.values_list("assignee_id", flat=True)) if native else []
        if project and (creating or attaching_project):
            from .project_assignment import validate_project_recipients

            validate_project_recipients(entity.workspace, project.pk, assignees, subjects=[user], request=request)
        if not creating:
            # Unchanged assignees may have been assigned by a published workflow.
            # A status/content edit must neither reject nor silently remove them.
            data.pop("assignee_ids", None)
        if attaching_project:
            from django.db import connection
            from django.db.models import Max
            from plane.db.models import IssueSequence
            from plane.utils.uuid import convert_uuid_to_integer

            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [convert_uuid_to_integer(project.id)])
            last_sequence = IssueSequence.objects.filter(project=project).aggregate(last=Max("sequence"))["last"] or 0
            previous_completed_at = native.completed_at
            previous_status = native.status
            native.project = project
            native.sequence_id = last_sequence + 1
        if creating and subtype and subtype.code in {"ticket-phone", "phone-call"}:
            from .workflow_engine import definition_for

            if definition_for(entity, subtype, project_id=project.pk if project else None) is None:
                if project:
                    completed = (
                        State.objects.filter(workspace=entity.workspace, project=project, semantic_code="done")
                        .order_by("sequence", "id")
                        .first()
                    )
                    if completed is None:
                        raise ValidationError(
                            {"project": "برای ثبت تماس تلفنی، وضعیت «انجام‌شده» باید در همین پروژه تعریف شده باشد."}
                        )
                    data["state_id"] = str(completed.pk)
                else:
                    data["status"] = "done"
        serializer = IssueCreateSerializer(
            native,
            data=data,
            partial=not creating,
            context={
                "project_id": project.id if project else None,
                "workspace_id": entity.workspace_id,
                "default_assignee_id": (None),
                "actor_id": user.id,
                "allowed_project_assignee_ids": list(map(str, assignees)) if project else None,
                "phone_interval_valid": bool(subtype and subtype.code in {"ticket-phone", "phone-call"}),
            },
        )
        # Metadata owns configurable priority choices; validate_values already checked this lookup.
        if "priority" in serializer.fields:
            from rest_framework import serializers

            serializer.fields["priority"] = serializers.CharField(required=False, max_length=30)
        serializer.is_valid(raise_exception=True)
        native = serializer.save(
            **(
                {"target_calendar": data["target_calendar"], "target_minutes": data["target_minutes"]}
                if target_duration is not None
                else {}
            )
        )
        if attaching_project:
            if previous_completed_at and native.state_id and native.state.semantic_code == previous_status:
                Issue.objects.filter(pk=native.pk).update(completed_at=previous_completed_at)
                native.completed_at = previous_completed_at
            # Keep the ticket identity and its related records when establishing its first project.
            IssueSequence._base_manager.filter(issue=native).update(project=project, sequence=native.sequence_id)
            for relation in Issue._meta.related_objects:
                model = relation.related_model
                if relation.field.name != "issue" or model is IssueSequence:
                    continue
                if any(field.name == "project" and field.is_relation for field in model._meta.fields):
                    model._base_manager.filter(
                        issue_id=native.id, workspace_id=entity.workspace_id, project_id__isnull=True
                    ).update(project_id=project.id)
        if routing_rule:
            from .ticket_routing import TicketRoutingService, AUTO

            if routing_rule is AUTO:
                TicketRoutingService.route_auto(native, actor_id=user.id)
            else:
                TicketRoutingService.route(native, routing_rule, actor_id=user.id)
        if not native.project_id:
            from .crm_notifications import notify_workspace_task

            notify_workspace_task(native, user.id, previous_task)
            return native
        from plane.utils.host import base_host

        requested_json = json.dumps(data, cls=DjangoJSONEncoder)
        from .ticket_batch_context import enqueue_issue_activity

        enqueue_issue_activity(
            dict(
                type="issue.activity.created" if creating else "issue.activity.updated",
                requested_data=requested_json,
                actor_id=str(user.id),
                issue_id=str(native.id),
                project_id=str(native.project_id),
                current_instance=previous_json,
                epoch=int(timezone.now().timestamp()),
                notification=True,
                origin=base_host(request=request, is_app=True) if request else "",
            )
        )
    elif adapter == "task":
        from plane.app.serializers.workspace_task import WorkspaceTaskSerializer
        from plane.app.services.crm_notifications import (
            notify_workspace_task,
            task_snapshot,
        )

        previous = task_snapshot(native) if native else None
        serializer = WorkspaceTaskSerializer(
            native,
            data=data,
            partial=not creating,
            context={"workspace_id": entity.workspace_id},
        )
        from rest_framework import serializers

        for name in ("priority", "status"):
            serializer.fields[name] = serializers.CharField(required=False, max_length=20)
        serializer.is_valid(raise_exception=True)
        native = serializer.save(workspace=entity.workspace, created_by_id=user.id) if creating else serializer.save()
        notify_workspace_task(native, user.id, previous)
    else:
        data = {**data, "reason": data.get("reason") or ""}
        if native and str(native.user_id) != str(data.get("user_id")):
            raise ValidationError("کاربر درخواست مرخصی قابل تغییر نیست.")
        native = native or UserAbsence(workspace=entity.workspace)
        for name, value in data.items():
            if name in {"starts_at", "ends_at"} and isinstance(value, str):
                value = datetime.fromisoformat(value)
            setattr(native, name, value)
        if not can_manage_absence(
            user,
            native.user,
            entity.workspace,
            "Absence.Create" if creating else "Absence.Edit",
            request=request,
        ):
            raise PermissionDenied("فقط مدیر بالادستی یا مدیر دارای مجوز می‌تواند این مرخصی را تغییر دهد.")
        try:
            native.full_clean(exclude=["created_by", "updated_by"])
        except DjangoValidationError as exc:
            raise ValidationError(getattr(exc, "message_dict", {"detail": exc.messages})) from exc
        native.save(created_by_id=user.id)
    return native


@transaction.atomic
def save_record(entity, user, payload, request=None, identifier=None, *, include_record=True):
    from .quotes import engine_write_refused

    if engine_write_refused(entity):
        # Ticket 7: quote versions are written only by the quote service (version lock, decisions).
        raise PermissionDenied("برآورد هزینه فقط از صفحهٔ تیکت ساخته، ویرایش و ارسال می‌شود.")
    ticket = entity.adapter in {"ticket", "task"}
    if ticket:
        from .ticket_core import lock_ticket

        if identifier is not None:
            lock_ticket(entity.workspace_id, identifier)
    else:
        Workspace.objects.select_for_update().get(id=entity.workspace_id)
        entity = EntityType.objects.select_for_update().get(id=entity.id)
    creating = identifier is None
    target_duration = payload.get("target_duration")
    if target_duration is not None and (not creating or entity.adapter != "ticket"):
        raise ValidationError("مدت تیکت فقط در ایجاد یا باکس مهلت انجام تغییر می‌کند.")
    if creating:
        require_action(entity, user, "create", request)
    if not entity.is_active and (creating or entity.view_settings.get("internal_correspondence") is not True):
        raise ValidationError("موجودیت غیرفعال قابل ثبت یا ویرایش نیست.")
    if not FormLayout.objects.filter(entity=entity, published__isnull=False).exists():
        raise ValidationError("ابتدا فرم این موجودیت را طراحی و منتشر کنید.")
    row, native = (None, None) if creating else get_record(entity, user, identifier, request, lock=True)
    if native:
        native = ADAPTERS[entity.adapter].objects.select_for_update().get(id=native.id)
    if not creating and payload.get("revision") != (
        native.revision if ticket and native is not None else (row.revision if row else 0)
    ):
        from .workflow_engine import Conflict

        raise Conflict()
    if not creating and entity.view_settings.get("internal_correspondence") is True:
        from .workflow_engine import actor_role, active_run, instance_for

        signed = EntityEvent.objects.filter(
            entity=entity, record_id=row.id, event_type="correspondence.signed"
        ).exists()
        active = instance_for(entity, row.id, active_only=True)
        if signed and (not active or not actor_role(user, active_run(active), entity.workspace)):
            raise PermissionDenied("این نسخه امضا شده است؛ فقط مسئول مرحلهٔ جاری می‌تواند فیلدهای مجاز را اصلاح کند.")
        if not signed and row.created_by_id != user.id:
            raise PermissionDenied("فقط درخواست‌دهنده می‌تواند پیش‌نویس خود را ویرایش کند.")
    subtype = row.subtype if row else None
    if not creating:
        submitted = payload.get("values", {})
        if not isinstance(submitted, dict):
            raise ValidationError("مقادیر فرم باید یک شیء باشند.")
        _, policy_fields = schema_fields(
            entity,
            subtype,
            version=row.form_version if entity.view_settings.get("internal_correspondence") is True else None,
        )
        actions = record_edit_actions(entity, user, native, request, row.id if row else None)
        if "ticket_call_date" in submitted and native and entity.adapter == "ticket" and subtype:
            from .ticket_core import ticket_assigned_to

            if submitted["ticket_call_date"] != (row.data or {}).get("ticket_call_date") and not (
                native.created_by_id == user.id or ticket_assigned_to(native, user)
            ):
                raise PermissionDenied("ویرایش تاریخ تیکت فقط برای سازنده یا مسئول فعلی مجاز است.")
        if not any(actions.values()) or any(
            not actions[field_edit_action(entity, policy_fields.get(code, {}))] for code in submitted
        ):
            raise PermissionDenied("مجوز ویرایش این فیلدها یا واگذاری/تغییر وضعیت این رکورد را ندارید.")
    if creating and payload.get("subtype"):
        subtype = get_object_or_404(
            EntityType,
            workspace=entity.workspace,
            parent=entity,
            code=payload["subtype"],
            is_active=True,
        )
        if not FormLayout.objects.filter(entity=subtype, published__isnull=False).exists():
            raise ValidationError("ابتدا فرم این زیرنوع را منتشر کنید.")
    if request:
        request._engine_record_id = str(identifier or "")
        request._engine_sidecar_id = row.id if row else None
    _, locked_fields = schema_fields(
        entity,
        subtype,
        version=row.form_version if row and entity.view_settings.get("internal_correspondence") is True else None,
    )
    if not ticket:
        list(
            FieldDefinition.objects.select_for_update()
            .filter(workspace=entity.workspace, code__in=locked_fields)
            .order_by("code")
        )
    old = all_values(entity, row, native, subtype)
    if entity.view_settings.get("internal_correspondence") is True:
        from .workflow_engine import definition_for, published_version, start_step, status_field, version_settings

        definition = definition_for(entity, subtype)
        pinned = row.workflow_version if row else None
        settings = version_settings(pinned) if pinned else definition.settings if definition else {}
        state_code = status_field(entity, settings) if definition or pinned else ""
        submitted_values = payload.get("values", {})
        if state_code and isinstance(submitted_values, dict) and state_code in submitted_values:
            supplied = submitted_values[state_code]
            expected = (
                start_step(published_version(definition).graph).get("status_code") if creating else old.get(state_code)
            )
            if supplied != expected:
                raise PermissionDenied("وضعیت مکاتبه را فقط گردش‌کار تغییر می‌دهد.")
    if not creating:
        from .workflow_engine import step_field_lock

        # A running workflow step owns the status and may lock fields it does not allow editing.
        locked = step_field_lock(entity, native.id if native else row.id, payload.get("values", {}), old, user)
        if locked:
            raise PermissionDenied(locked)
    values, fields = validate_values(
        entity,
        user,
        payload.get("values", {}),
        old,
        subtype,
        creating,
        request,
        form_version=row.form_version if row and entity.view_settings.get("internal_correspondence") is True else None,
        native=native,
        table=not creating and payload.get("surface") == "table",
    )
    if entity.view_settings.get("correspondence"):
        from .correspondence_types import validate_common

        validate_common(values, old, fields, user, entity, creating)
    initial_revision = native.revision if ticket and native is not None else None
    if (
        not creating
        and not payload.get("relation_data")
        and all(old.get(code) == value for code, value in values.items())
    ):
        return (
            record_payload(entity, user, row, native, request)
            if include_record
            else {"id": str(native.id if native else row.id), "revision": native.revision if ticket else row.revision}
        )
    routing_rule = None
    if payload.get("routing_rule_id"):
        if not creating or entity.adapter != "ticket":
            raise ValidationError("قاعده ارجاع فقط هنگام ایجاد تیکت قابل انتخاب است.")
        from .ticket_routing import usable_rule

        routing_rule = usable_rule(entity.workspace, payload["routing_rule_id"])
        if routing_rule is None:
            raise ValidationError({"routing_rule_id": "قاعدهٔ ارجاع معتبر یا فعال نیست."})
    if entity.adapter:
        try:
            if entity.adapter == "ticket" and subtype and subtype.code in {"ticket-phone", "phone-call"}:
                from .entity_issue_types import phone_interval

                if not creating and "ticket_call_date" in payload.get("values", {}) and not values.get("ticket_call_date"):
                    raise ValidationError({"ticket_call_date": "تاریخ تیکت را انتخاب کنید."})
                if creating and not values.get("ticket_call_date"):
                    from .work_calendar import calendar_zone

                    values["ticket_call_date"] = timezone.localdate(timezone=calendar_zone(entity.workspace)).isoformat()
                interval_fields = ("ticket_phone_date", "ticket_phone_from", "ticket_phone_to")
                interval_available = all(
                    key in fields
                    and fields[key]["is_active"]
                    and not fields[key]["hidden_from_form"]
                    and not fields[key]["config"].get("hidden")
                    and condition(fields[key]["config"].get("visible_if"), values, fields)
                    for key in interval_fields
                )
                if (
                    interval_available
                    and all(not empty(values.get(key)) for key in interval_fields)
                    and (creating or any(key in payload.get("values", {}) for key in interval_fields))
                ):
                    values.update(phone_interval(values, entity.workspace))
                if target_duration is not None:
                    from .ticket_duration import duration_minutes

                    if duration_minutes(target_duration):
                        raise ValidationError(
                            {
                                "target_duration": "برای تماس تلفنی تاریخ و ساعت شروع و پایان را وارد کنید؛ مهلت انجام ندارد."
                            }
                        )
                target_duration = None
            native = save_native(entity, user, values, fields, native, request, subtype, routing_rule, target_duration)
        except ValidationError as exc:
            if isinstance(exc.detail, dict):
                names = {
                    field["binding"].get("source"): code
                    for code, field in fields.items()
                    if field["binding"].get("source")
                }
                raise ValidationError({names.get(key, key): message for key, message in exc.detail.items()})
            raise
        for code, field in fields.items():
            source = field["binding"].get("source")
            if source:
                values[code] = (
                    list(
                        map(
                            str,
                            native.issue_assignee.filter(deleted_at__isnull=True)
                            .order_by("created_at", "id")
                            .values_list("assignee_id", flat=True),
                        )
                    )
                    if source == "assignee_ids"
                    else json_value(native_value(entity, native, source))
                )
            elif is_ticket_recipient_alias(entity, field):
                assignees = list(
                    native.issue_assignee.filter(deleted_at__isnull=True)
                    .order_by("created_at", "id")
                    .values_list("assignee_id", flat=True)
                )
                values[code] = str(assignees[0]) if assignees else None
    custom = {
        code: value
        for code, value in values.items()
        if not fields.get(code, {}).get("binding", {}).get("source")
        and fields.get(code, {}).get("kind") != "computed"
        and not fields.get(code, {}).get("config", {}).get("auto_number")
    }
    if row is None and native is not None and entity.adapter:
        row = EntityRecord.objects.filter(entity=entity, source_id=native.id).first()
    # Keep deactivated/unbound historical values, which are intentionally not in the current schema.
    custom = {**(row.data if row else {}), **custom}
    if row is None:
        number = allocate_record_number(entity)
        form = FormLayout.objects.filter(entity=subtype or entity).first()
        pinned_workflow = None
        if entity.view_settings.get("internal_correspondence") is True:
            from .workflow_engine import definition_for, published_version

            definition = definition_for(entity, subtype)
            if definition is None or not form or not form.published_id:
                raise ValidationError("برای این نوع مکاتبه هنوز مسیر تأیید منتشر نشده است.")
            pinned_workflow = published_version(definition)
        from .correspondence_documents import snapshot

        row = EntityRecord.objects.create(
            entity=entity,
            workspace=entity.workspace,
            subtype=subtype,
            source_id=native.id if native else None,
            number=number,
            data=custom,
            revision=native.revision if ticket else 1,
            form_version=form.published if form else None,
            workflow_version=pinned_workflow,
            correspondence_settings=snapshot(entity) if pinned_workflow else {},
            created_by_id=user.id,
        )
    else:
        if ticket:
            from .ticket_core import advance_ticket_revision

            native.refresh_from_db()
            if row.data != custom and initial_revision == native.revision:
                advance_ticket_revision(native)
        row.data, row.revision = custom, (native.revision if ticket else row.revision + 1)
        if creating and subtype:
            row.subtype = subtype
        row.save()
    if creating:
        from .entity_numbering import assign_numbers

        assign_numbers(row)
        values.update(row.data)
    from .entity_relations import save_relation_links

    links_changed = save_relation_links(entity, row, user, values, fields, request)
    if ticket and links_changed and native.revision == initial_revision:
        from .ticket_core import advance_ticket_revision

        advance_ticket_revision(native)
        row.revision = native.revision
    phone_completed = (
        creating and entity.adapter == "ticket" and subtype and subtype.code in {"ticket-phone", "phone-call"}
    )
    phone_has_workflow = False
    if phone_completed:
        from .workflow_engine import definition_for

        phone_has_workflow = definition_for(entity, subtype, project_id=native.project_id) is not None
        from .support_activities import create as create_support_activity
        from .ticket_core import customers_of

        customers = customers_of(native, user, request)
        if len(customers) == 1 and values.get("ticket_phone_started_at") and values.get("ticket_phone_ended_at"):
            create_support_activity(
                entity.workspace,
                user,
                {
                    "customer_id": customers[0]["id"],
                    "issue_id": str(native.id),
                    "kind": "phone",
                    "starts_at": values["ticket_phone_started_at"],
                    "ends_at": values["ticket_phone_ended_at"],
                    "summary": native.name,
                    "confirm": True,
                },
                request,
            )
        if native.project_id and not phone_has_workflow:
            completed = (
                State.objects.filter(workspace=entity.workspace, project_id=native.project_id, semantic_code="done")
                .order_by("sequence", "id")
                .first()
            )
            if completed is None:
                raise ValidationError({"project": "وضعیت انجام‌شده برای این پروژه تعریف نشده است."})
            native.state = completed
            native.save(update_fields=["state", "updated_at"])
            values["ticket_state"] = str(completed.id)
        elif not phone_has_workflow:
            native.status = "done"
            native.save(update_fields=["status", "updated_at"])
        if "task_status" in fields and not phone_has_workflow:
            row.data = {**row.data, "task_status": "done"}
            row.save(update_fields=["data", "updated_at"])
            values["task_status"] = "done"
    FieldDefinition.objects.filter(workspace=entity.workspace, code__in=fields, used_at__isnull=True).update(
        used_at=timezone.now()
    )
    public_id = native.id if native else row.id
    for code, field in fields.items():
        if field["kind"] == "file" and values.get(code):
            FileAsset.objects.filter(workspace=entity.workspace, id__in=values[code], entity_type="CRM_FIELD").update(
                entity_identifier=str(public_id)
            )
    emit(
        entity,
        user,
        "record.created" if creating else "record.updated",
        public_id,
        before=None if creating else old,
        after=values,
        metadata={
            "revision_before": initial_revision or 0,
            "revision_after": native.revision if ticket else row.revision,
        },
    )
    ticket_date_changed = (
        ticket and not creating and "ticket_call_date" in payload.get("values", {})
        and old.get("ticket_call_date") != values.get("ticket_call_date")
    )
    if ticket_date_changed:
        from .ticket_core import record

        record(
            native, user, "ticket.field_changed", field="ticket_call_date",
            before=old.get("ticket_call_date"), after=values.get("ticket_call_date"), field_title="تاریخ تیکت",
        )
    for code, value in values.items():
        if old.get(code) != value and not (code == "ticket_call_date" and ticket_date_changed):
            emit(
                entity,
                user,
                (
                    "record.status_changed"
                    if fields.get(code, {}).get("binding", {}).get("source") in {"state_id", "status"}
                    else "record.field_changed"
                ),
                public_id,
                code,
                old.get(code),
                value,
                metadata={
                    "revision_before": initial_revision or 0,
                    "revision_after": native.revision if ticket else row.revision,
                },
            )
    if (
        creating
        and (not phone_completed or phone_has_workflow)
        and entity.view_settings.get("internal_correspondence") is not True
    ):
        from .workflow_actions import auto_start

        # Same transaction: a record of a type with a published workflow starts it immediately.
        if auto_start(entity, subtype, public_id, user, request=request):
            row.refresh_from_db()
            if native is not None:
                native.refresh_from_db()
    elif not creating:
        from .workflow_actions import record_changed

        status_change = any(
            field.get("binding", {}).get("source") in {"work_status", "state_id", "status"}
            and old.get(code) != values.get(code)
            for code, field in fields.items()
        )
        if record_changed(
            entity,
            public_id,
            user,
            request=request,
            status_change=status_change,
            changed_fields={code for code, value in values.items() if old.get(code) != value},
        ):
            row.refresh_from_db()
            if native is not None:
                native.refresh_from_db()
    if ticket:
        from .ticket_core import sync_ticket_revision

        native.refresh_from_db()
        sync_ticket_revision(native)
        row.revision = native.revision
    if not include_record:
        return {"id": str(public_id), "revision": row.revision}
    result = record_payload(entity, user, row, native, request)
    result["warnings"] = getattr(request, "_engine_unique_warnings", [])
    return result


def references_to(entity, identifier):
    """Return potential reverse references; callers still apply source record and field access."""
    fields = FieldDefinition.objects.filter(workspace=entity.workspace, relation_entity=entity)
    for field in fields:
        for source_entity in EntityType.objects.filter(workspace=entity.workspace, parent__isnull=True):
            _, definitions = schema_fields(source_entity)
            for subtype in source_entity.subtypes.all():
                _, subtype_fields = schema_fields(source_entity, subtype)
                definitions.update(subtype_fields)
            definition = definitions.get(field.code)
            if not definition:
                continue
            source = definition["binding"].get("source")
            if source and source_entity.adapter:
                kwargs = {source: identifier}
                native_ids = base_native_rows(source_entity).filter(**kwargs).values_list("id", flat=True)
                for native_id in native_ids:
                    yield source_entity, field, str(native_id)
            else:
                for row in EntityRecord.objects.filter(entity=source_entity, is_active=True).filter(
                    Q(**{f"data__{field.code}": str(identifier)})
                    | Q(**{f"data__{field.code}__contains": [str(identifier)]})
                ):
                    yield source_entity, field, str(row.source_id or row.id)


@transaction.atomic
def delete_record(entity, user, identifier, request=None, deactivate=None, confirm=False):
    from .quotes import engine_write_refused

    if engine_write_refused(entity):
        # Ticket 7: quote versions are written only by the quote service (version lock, decisions).
        raise PermissionDenied("برآورد هزینه فقط از صفحهٔ تیکت ساخته، ویرایش و ارسال می‌شود.")
    ticket = entity.adapter in {"ticket", "task"}
    if ticket:
        from .ticket_core import lock_ticket

        lock_ticket(entity.workspace_id, identifier)
    else:
        Workspace.objects.select_for_update().get(id=entity.workspace_id)
        EntityType.objects.select_for_update().get(id=entity.id)
    require_action(entity, user, "edit" if deactivate is not None else "delete", request)
    row, native = get_record(entity, user, identifier, request, lock=True)
    if (
        entity.view_settings.get("internal_correspondence") is True
        and EntityEvent.objects.filter(entity=entity, record_id=row.id, event_type="correspondence.signed").exists()
    ):
        raise PermissionDenied("درخواست امضاشده حذف یا غیرفعال نمی‌شود؛ برای پایان‌دادن از اقدام گردش‌کار استفاده کنید.")
    from .entity_relations import before_delete

    if deactivate is not False:
        impacts = before_delete(
            entity,
            identifier,
            user,
            request,
            apply=True,
            mode="deactivate" if deactivate else "delete",
        )
        if deactivate is None and any(impact["behavior"] == "soft_deactivate" for impact in impacts):
            # Soft deactivation: the record stays, links stay, it is only marked inactive.
            require_action(entity, user, "edit", request)
            deactivate = True
    refs = list(references_to(entity, identifier))
    if refs and not confirm:
        from rest_framework.exceptions import APIException

        exc = APIException(
            {
                "detail": "این رکورد ارتباط فعال دارد. تأیید صریح برای ادامه لازم است.",
                "reference_count": len(refs),
            }
        )
        exc.status_code = 409
        raise exc
    before = all_values(entity, row, native)
    if deactivate is not None:
        if native and entity.adapter in {"user", "unit"}:
            from .entity_directory import save_directory

            save_directory(entity, user, {"is_active": not deactivate}, native, request)
        if not row:
            row = EntityRecord.objects.create(
                entity=entity,
                workspace=entity.workspace,
                source_id=native.id,
                number=allocate_record_number(entity),
                data={},
                created_by_id=user.id,
            )
        if ticket:
            from .ticket_core import advance_ticket_revision

            if row.is_active != (not deactivate):
                advance_ticket_revision(native)
        row.is_active, row.revision = not deactivate, native.revision if ticket else row.revision + 1
        row.save()
        emit(
            entity,
            user,
            "record.deactivated" if deactivate else "record.activated",
            UUID(str(identifier)),
        )
    else:
        if native:
            if entity.adapter in {"user", "unit"}:
                from .entity_directory import delete_directory

                delete_directory(entity, native, request)
            elif entity.adapter == "leave":
                if not can_manage_absence(user, native.user, entity.workspace, "Absence.End", request=request):
                    raise PermissionDenied()
                native.status = "ended" if native.starts_at <= timezone.now() else "cancelled"
                native.save()
            else:
                native.delete()
        if row:
            row.deleted_at = timezone.now()
            row.save()
        emit(entity, user, "record.deleted", UUID(str(identifier)), before=before)


def apply_workflow_status(entity, actor, record_id, status_code, metadata=None):
    """Write a workflow step's status onto the record; runs inside the caller's transaction.

    The workflow is the authorization for this write (the caller checked who may
    run the transition). The record keeps owning its status: the same status
    validation (active ``task-status`` value, ``UserAbsence`` rules such as no
    overlapping scheduled absences), the record revision and the
    ``record.status_changed`` event of a normal save are kept.
    Returns True when the status changed.
    """
    from .workflow_engine import record_source, status_field

    metadata = metadata or {}
    source = record_source(entity)
    if source is not None:
        return source.apply_status(entity, actor, record_id, status_code, metadata)
    field = status_field(entity, metadata.get("definition_settings"))
    if entity.adapter == "leave":
        native = UserAbsence.objects.select_for_update().get(workspace=entity.workspace, id=record_id)
        before = native.status
        if before == status_code:
            return False
        if status_code not in UserAbsence.Status.values:
            raise ValidationError("وضعیت مرحله برای درخواست مرخصی معتبر نیست.")
        native.status = status_code
        try:
            native.full_clean(exclude=["created_by", "updated_by"])
        except DjangoValidationError as exc:
            if "starts_at" in getattr(exc, "message_dict", {}):
                raise ValidationError("این بازهٔ مرخصی با غیبت ثبت‌شدهٔ دیگری هم‌پوشانی دارد و قابل تأیید نیست.") from exc
            raise ValidationError("اطلاعات درخواست مرخصی معتبر نیست.") from exc
        native.save(update_fields=["status", "updated_at"])
        after = status_code
    elif entity.adapter in {"ticket", "task"}:
        from .ticket_core import lock_ticket

        lock_ticket(entity.workspace_id, record_id)
        native = ADAPTERS[entity.adapter].objects.select_for_update().get(workspace=entity.workspace, id=record_id)
        status_choice = LookupValue.objects.filter(
            category__workspace=entity.workspace,
            category__code="task-status",
            category__is_active=True,
            code=status_code,
            is_active=True,
        ).first()
        if status_choice is None:
            raise ValidationError("وضعیت مرحله در فهرست وضعیت کارها فعال نیست.")
        if entity.adapter == "ticket" and native.project_id:
            state = (
                State.objects.filter(
                    workspace=entity.workspace,
                    project_id=native.project_id,
                    semantic_code=status_code,
                )
                .order_by("sequence", "id")
                .first()
            )
            if state is None:
                raise ValidationError("پروژهٔ این کار وضعیتی متناظر با وضعیت مرحلهٔ گردش‌کار ندارد.")
            before, after = str(native.state_id or ""), str(state.id)
            if before == after:
                return False
            native.state = state
            from .ticket_batch_context import ticket_write

            with ticket_write(
                "workflow", **{key: value for key, value in metadata.items() if key != "definition_settings"}
            ):
                native.save()
        else:
            before, after = native.status, status_code
            if before == after:
                return False
            native.status = status_code
            from .ticket_batch_context import ticket_write

            with ticket_write(
                "workflow", **{key: value for key, value in metadata.items() if key != "definition_settings"}
            ):
                native.save()
    else:
        row = EntityRecord.objects.select_for_update().get(entity=entity, id=record_id)
        if not field:
            raise ValidationError("فیلد وضعیت این موجودیت در گردش‌کار تعیین نشده است.")
        before, after = row.data.get(field), status_code
        if before == after:
            return False
        row.data = {**row.data, field: status_code}
        row.revision += 1
        row.save()
    if entity.adapter:
        from .entity_directory import ensure_directory_record

        sidecar = ensure_directory_record(entity, native)
        sidecar = EntityRecord.objects.select_for_update().get(id=sidecar.id)
        sidecar.revision = native.revision if entity.adapter in {"ticket", "task"} else sidecar.revision + 1
        sidecar.save(update_fields=["revision", "updated_at"])
    emit(
        entity,
        actor,
        "record.status_changed",
        record_id,
        field,
        before,
        after,
        metadata={key: value for key, value in metadata.items() if key != "definition_settings"},
    )
    return True
