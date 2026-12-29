"""Apply the same published field policies to existing native record endpoints.

This adapter keeps old clients usable, including a custom_fields write envelope,
without creating another validation or custom-value implementation.
"""

import re

from django.db import transaction, ProgrammingError
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied


def native_route(path, method=None):
    match = re.fullmatch(r"/api/(?:v1/)?workspaces/([^/]+)/(.*)", path)
    if not match:
        return None
    slug, tail = match.groups()
    membership = re.fullmatch(r"members/(?:([a-f0-9-]+)/)?", tail)
    if membership:
        return slug, "user", membership[1], None
    for pattern, adapter in (
        (r"projects/([a-f0-9-]+)/issues/(?:([a-f0-9-]+)/)?", "ticket"),
        (r"tasks/(?:([a-f0-9-]+)/)?", "ticket"),
        (r"organization/absences/(?:([a-f0-9-]+)/)?", "leave"),
        (r"projects/(?:([a-f0-9-]+)/|details/)?", "project"),
        (r"issues/", "ticket"),
        (r"organization/units/(?:([a-f0-9-]+)/)?", "unit"),
        (r"organization/users/([a-f0-9-]+)/", "user"),
    ):
        matched = re.fullmatch(pattern, tail)
        if matched:
            groups = matched.groups()
            return (
                slug,
                adapter,
                groups[-1] if groups else None,
                groups[0] if adapter == "ticket" and len(groups) == 2 else None,
            )
    return None


def native_entity(route):
    from plane.db.models import EntityType
    from .entity_schema import schema_request_cache

    cache = schema_request_cache.get()
    key = ("native-entity", route[0], route[1])
    if cache is not None and key in cache:
        return cache[key]
    try:
        with transaction.atomic():
            result = (
                EntityType.objects.select_related("workspace")
                .filter(workspace__slug=route[0], adapter=route[1], parent__isnull=True)
                .first()
            )
        if cache is not None:
            cache[key] = result
        return result
    except ProgrammingError as exc:
        # Source is bind-mounted during development, before the one-time migration.
        if getattr(exc.__cause__, "sqlstate", None) == "42P01":
            return None
        raise


def prepare_native_request(request):
    route = native_route(request.path, request.method)
    if not route:
        return
    entity = native_entity(route)
    if not entity:
        return
    from plane.db.models import EntityRecord, Workspace, EntityType, FieldDefinition
    from .entity_records import all_values, validate_values, base_native_rows
    from .entity_schema import schema_fields, role_ids, can_field

    if request.method in {"GET", "HEAD"}:
        _, fields = schema_fields(entity)
        roles = role_ids(request.user, entity.workspace)
        denied = {
            f["binding"].get("source")
            for f in fields.values()
            if not can_field(f, roles) or f["config"].get("hidden") or f["config"].get("visible_if")
        }
        denied.discard(None)
        if denied:
            query = request.query_params
            if (
                query.get("search")
                or any(query.get(key) for key in denied)
                or any(
                    any(source in str(query.get(key, "")) for source in denied)
                    for key in ("order_by", "group_by", "filters", "filter")
                )
            ):
                raise PermissionDenied("جستجو یا فیلتر روی فیلدی که مجوز مشاهده آن را ندارید مجاز نیست.")
        return
    if request.method not in {"POST", "PATCH", "PUT", "DELETE"}:
        return
    ticket = entity.adapter in {"ticket", "task"}
    if not ticket:
        Workspace.objects.select_for_update().get(id=entity.workspace_id)
        entity = EntityType.objects.select_for_update().get(id=entity.id)
    identifier = route[2]
    membership_route = entity.adapter == "user" and "/members/" in request.path
    if membership_route and identifier:
        from plane.db.models import WorkspaceMember

        identifier = (
            WorkspaceMember.objects.filter(workspace=entity.workspace, id=identifier)
            .values_list("member_id", flat=True)
            .first()
        )
        if identifier is None:
            return  # Preserve the native missing-membership response.
    if ticket and identifier:
        from .ticket_core import lock_ticket

        lock_ticket(entity.workspace_id, identifier)
    native = None
    if identifier:
        rows = base_native_rows(entity).filter(id=identifier)
        if rows.query.distinct:
            # PostgreSQL locks physical rows; apply the visibility subquery before locking.
            rows = rows.model._default_manager.filter(id__in=rows.order_by().values("id"))
        native = rows.select_for_update(of=("self",)).first()
    if ticket and native is not None:
        from .ticket_core import check_ticket_revision

        check_ticket_revision(native, request.data)
    if identifier and native is None:
        return  # Let the native endpoint preserve its existing missing-record response.
    if (
        native is not None
        and entity.adapter in {"ticket", "task"}
        and any(field in request.data for field in ("assignee_id", "assignee_ids", "assignees"))
    ):
        raise PermissionDenied("تغییر گیرنده فقط از طریق ارجاع تیکت مجاز است.")
    sidecar = (
        EntityRecord.objects.filter(entity=entity, source_id=native.id).select_related("subtype").first()
        if native
        else None
    )
    subtype = sidecar.subtype if sidecar else None
    if entity.adapter == "ticket":
        from plane.db.models import IssueType
        from .entity_issue_types import sync_native_subtype

        supplied_type = (
            request.data.get("type", request.data.get("type_id")) if request.method not in {"GET", "HEAD"} else None
        )
        if supplied_type:
            from django.shortcuts import get_object_or_404
            from uuid import UUID

            try:
                supplied_type = UUID(str(supplied_type))
            except (ValueError, TypeError):
                raise ValidationError("شناسه نوع تیکت معتبر نیست.")

            subtype = sync_native_subtype(
                get_object_or_404(
                    IssueType,
                    workspace=entity.workspace,
                    id=supplied_type,
                    is_active=True,
                )
            )
        elif native and native.type_id and not subtype:
            subtype = sync_native_subtype(native.type)
    old = all_values(entity, sidecar, native, subtype)
    if request.method == "DELETE":
        from .entity_relations import before_delete

        before_delete(entity, native.id, request.user, request)
        from .entity_records import references_to

        if (
            native
            and next(references_to(entity, native.id), None)
            and request.query_params.get("confirm_relations") != "true"
        ):
            from rest_framework.exceptions import APIException

            exc = APIException("این رکورد ارتباط فعال دارد؛ حذف به تأیید صریح نیاز دارد.")
            exc.status_code = 409
            raise exc
        request._engine_native_change = (
            entity,
            sidecar,
            native,
            old,
            {},
            None,
            subtype,
        )
        return
    _, fields = schema_fields(entity, subtype)
    if not ticket:
        list(
            FieldDefinition.objects.select_for_update()
            .filter(workspace=entity.workspace, code__in=fields)
            .order_by("code")
        )
    custom = request.data.get("custom_fields", {})
    if not isinstance(custom, dict):
        raise ValidationError({"custom_fields": "مقادیر فیلدهای سفارشی باید یک شیء باشند."})
    submitted = dict(custom)
    existing_identity = None
    if membership_route and request.method == "POST":
        from plane.db.models import User, OrganizationRole

        existing_identity = User.objects.filter(email__iexact=str(request.data.get("email", "")).strip()).first()
        request._engine_invite_existing = bool(existing_identity)
    if membership_route and (request.method == "POST" or "role" in request.data):
        from plane.db.models import OrganizationRole

        default_role = OrganizationRole.objects.filter(
            workspace=entity.workspace,
            system_key=("admin" if str(request.data.get("role", "15")) == "20" else "member"),
        ).first()
    for code, field in fields.items():
        source = field["binding"].get("source")
        aliases = [source] if source else []
        if source == "work_status":
            aliases = ["state_id", "status"]
        if source and source.endswith("_id"):
            aliases.append(source[:-3])
        for alias in aliases:
            if alias in request.data:
                submitted[code] = request.data[alias]
                break
        if source == "assignee_ids" and "assignee_id" in request.data:
            submitted[code] = [request.data["assignee_id"]] if request.data["assignee_id"] else []
        if (
            membership_route
            and source == "role_ids"
            and source not in request.data
            and (request.method == "POST" or "role" in request.data)
        ):
            submitted[code] = [str(default_role.id)] if default_role else []
        if membership_route and request.method == "POST":
            if source == "display_name" and not submitted.get(code):
                submitted[code] = (existing_identity.display_name if existing_identity else "") or str(
                    request.data.get("email", "")
                ).split("@")[0]
            elif source == "username" and source not in request.data:
                from uuid import uuid4

                submitted[code] = existing_identity.username if existing_identity else f"u-{uuid4().hex[:24]}"
            elif source == "password" and existing_identity:
                submitted.pop(code, None)
        if source == "project_id" and route[3] and not native:
            submitted[code] = route[3]
    request._engine_record_id = str(native.id) if native else ""
    request._engine_sidecar_id = sidecar.id if sidecar else None
    if native is not None:
        from .workflow_engine import step_field_lock

        locked = step_field_lock(entity, native.id, submitted, old, request.user)
        if locked:
            raise PermissionDenied(locked)
    values, fields = validate_values(
        entity, request.user, submitted, old, subtype, native is None, request, native=native,
        table=bool(
            ticket and native and submitted and not custom
            and all(fields[code]["binding"].get("source") in {"work_status", "status", "state_id"} for code in submitted)
        ),
    )
    if native is None:
        for code, field in fields.items():
            source = field["binding"].get("source")
            if (
                source
                and source not in request.data
                and values.get(code) is not None
                and not source.endswith("_id")
                and not (membership_route and source == "role_ids")
            ):
                if hasattr(request.data, "_mutable"):
                    request.data._mutable = True
                destination = (
                    (
                        "state_id"
                        if route[3] or request.data.get("project_id") or native and native.project_id
                        else "status"
                    )
                    if source == "work_status"
                    else source
                )
                request.data[destination] = values[code]
    request._engine_native_change = (
        entity,
        sidecar,
        native,
        old,
        values,
        fields,
        subtype,
    )


def finish_native_change(request, response):
    context = getattr(request, "_engine_native_change", None)
    if not context or response.status_code >= 400:
        return
    from plane.db.models import (
        EntityRecord,
        FieldDefinition,
        FormLayout,
        FileAsset,
    )
    from .entity_records import all_values, emit, base_native_rows

    entity, sidecar, previous, old, values, fields, subtype = context
    if request.method == "DELETE":
        from .entity_relations import before_delete

        before_delete(entity, previous.id, request.user, request, apply=True)
        if sidecar:
            sidecar.deleted_at = timezone.now()
            sidecar.save()
        emit(entity, request.user, "record.deleted", previous.id, before=old)
        return
    identifier = (
        previous.id
        if previous
        else (response.data.get("id") if isinstance(getattr(response, "data", None), dict) else None)
    )
    if entity.adapter == "user" and not previous and isinstance(response.data, dict):
        member = response.data.get("member")
        if isinstance(member, dict):
            identifier = member.get("id")
    if not identifier:
        return
    native = base_native_rows(entity).filter(id=identifier).first()
    if not native:
        return
    if sidecar is None:
        sidecar = EntityRecord.objects.filter(entity=entity, source_id=native.id).first()
    custom = {
        key: value
        for key, value in values.items()
        if not fields.get(key, {}).get("binding", {}).get("source")
        and fields.get(key, {}).get("kind") != "computed"
        and not fields.get(key, {}).get("config", {}).get("auto_number")
    }
    if not sidecar:
        form = FormLayout.objects.filter(entity=entity).first()
        from .entity_identifiers import allocate_record_number

        sidecar = EntityRecord(
            entity=entity,
            workspace=entity.workspace,
            source_id=native.id,
            subtype=subtype,
            number=allocate_record_number(entity),
            data=custom,
            revision=native.revision if entity.adapter in {"ticket", "task"} else 1,
            form_version=form.published if form else None,
        )
        sidecar.save(created_by_id=request.user.id)
        from .entity_numbering import assign_numbers

        assign_numbers(sidecar)
    else:
        merged = {**sidecar.data, **custom}
        if entity.adapter in {"ticket", "task"}:
            from .ticket_core import advance_ticket_revision

            if (
                (merged != sidecar.data or sidecar.subtype_id != (subtype.id if subtype else None))
                and previous
                and native.revision == previous.revision
            ):
                advance_ticket_revision(native)
            sidecar.revision = native.revision
        else:
            sidecar.revision += 1
        sidecar.data = merged
        sidecar.subtype = subtype
        sidecar.save()
    if entity.adapter == "unit":
        sidecar.is_active = native.is_active
        sidecar.save(update_fields=["is_active", "updated_at"])
    elif entity.adapter == "user":
        from plane.db.models import WorkspaceMember

        sidecar.is_active = WorkspaceMember.objects.filter(
            workspace=entity.workspace, member=native, is_active=True
        ).exists()
        sidecar.save(update_fields=["is_active", "updated_at"])
    FieldDefinition.objects.filter(workspace=entity.workspace, code__in=fields, used_at__isnull=True).update(
        used_at=timezone.now()
    )
    actual = all_values(entity, sidecar, native)
    from .entity_relations import save_relation_links

    save_relation_links(entity, sidecar, request.user, actual, fields, request)
    for code, field in fields.items():
        if field["kind"] == "file" and actual.get(code):
            FileAsset.objects.filter(workspace=entity.workspace, id__in=actual[code], entity_type="CRM_FIELD").update(
                entity_identifier=str(native.id)
            )
    emit(
        entity,
        request.user,
        "record.updated" if previous else "record.created",
        native.id,
        before=old if previous else None,
        after=actual,
    )
    if getattr(request, "_engine_unique_warnings", None) and isinstance(response.data, dict):
        response.data["warnings"] = request._engine_unique_warnings
    for code, value in actual.items():
        if value != old.get(code):
            emit(
                entity,
                request.user,
                (
                    "record.status_changed"
                    if fields.get(code, {}).get("binding", {}).get("source") in {"state_id", "status", "work_status"}
                    else "record.field_changed"
                ),
                native.id,
                code,
                old.get(code),
                value,
            )

    if previous is not None:
        from .workflow_actions import record_changed

        status_change = any(
            field.get("binding", {}).get("source") in {"work_status", "state_id", "status"}
            and old.get(code) != actual.get(code)
            for code, field in fields.items()
        )
        if record_changed(
            entity,
            native.id,
            request.user,
            request=request,
            status_change=status_change,
            changed_fields={code for code, value in actual.items() if old.get(code) != value},
        ):
            native.refresh_from_db()
            for key in ("status", "state_id", "assignee_id"):
                if isinstance(response.data, dict) and key in response.data:
                    value = getattr(native, key, None)
                    response.data[key] = str(value) if value is not None else None

    if entity.adapter in {"ticket", "task"} and isinstance(response.data, dict):
        from .ticket_core import sync_ticket_revision

        native.refresh_from_db()
        sync_ticket_revision(native)
        response.data["revision"] = native.revision


def mask_native_response(request, response, objects=None, *, table=False):
    route = native_route(request.path)
    if response.status_code >= 400 or not hasattr(response, "data"):
        return
    # Trusted, server-built table projections already identify the native record
    # families. Do not load unrelated project/leave schemas for every work page.
    targets = getattr(response, "_native_mask_targets", None)
    if objects is None and targets is not None:
        original = request.path
        match = re.match(r"/api/(?:v1/)?workspaces/([^/]+)/", original)
        if match:
            try:
                for suffix, items in targets.items():
                    if items:
                        request.path = f"/api/workspaces/{match[1]}/{suffix}"
                        mask_native_response(request, response, items, table=True)
            finally:
                request.path = original
            return
    if objects is None:
        from uuid import UUID

        objects = []

        def collect(data):
            if isinstance(data, list):
                for item in data:
                    collect(item)
            elif isinstance(data, dict):
                if data.get("id"):
                    try:
                        UUID(str(data["id"]))
                        objects.append(data)
                    except (ValueError, TypeError):
                        pass
                for value in data.values():
                    if isinstance(value, (dict, list)):
                        collect(value)

        collect(response.data)
    # Counts and other envelopes contain no native records to mask.
    if not objects:
        return
    if not route:
        match = re.match(r"/api/(?:v1/)?workspaces/([^/]+)/", request.path)
        if not match or "/engine/" in request.path:
            return
        original = request.path
        try:
            for suffix in ("issues/", "tasks/", "projects/", "organization/absences/"):
                request.path = f"/api/workspaces/{match[1]}/{suffix}"
                mask_native_response(request, response, objects)
        finally:
            request.path = original
        return
    entity = native_entity(route)
    if not entity:
        return
    from .entity_records import all_values, base_native_rows
    from .entity_schema import schema_fields, role_ids, can_field, table_field
    from .entity_rules import condition

    _, fields = schema_fields(entity)
    roles = role_ids(request.user, entity.workspace)
    guarded = [
        f
        for f in fields.values()
        if f["binding"].get("source")
        and (
            not can_field(f, roles, edit=True)
            or f["config"].get("hidden") or f["hidden_from_form"]
            or table and not table_field(f)
            or f["config"].get("readonly")
            or f["config"].get("visible_if")
        )
    ]
    if not guarded:
        return
    aliases = {
        "name": {"name", "title"},
        "description_html": {
            "description_html",
            "description_json",
            "description_binary",
            "description_stripped",
            "description",
        },
        "state_id": {
            "state",
            "state_id",
            "state_detail",
            "state__group",
            "completed_at",
        },
        "work_status": {
            "state",
            "state_id",
            "state_detail",
            "state__group",
            "status",
            "completed_at",
        },
        "assignee_ids": {"assignee_ids", "assignees", "assignee_detail"},
        "assignee_id": {"assignee_id", "assignee", "assignee_detail"},
        "user_id": {"user", "user_id", "user_name"},
        "project_id": {"project_id", "project", "project_detail", "project_context"},
        "type_id": {"type_id", "type", "ticket_type"},
        "project_lead_id": {"project_lead_id", "project_lead"},
    }
    from uuid import UUID

    identifiers = []
    for item in objects:
        try:
            identifiers.append(UUID(str(item["id"])))
        except (ValueError, TypeError):
            pass
    needs_values = any(field["config"].get("visible_if") for field in guarded)
    native_rows = base_native_rows(entity).filter(id__in=identifiers)
    if not needs_values:
        native_rows = native_rows.only("id")
    natives = {str(row.id): row for row in native_rows}
    for item in objects:
        native = natives.get(str(item["id"]))
        if not native:
            continue
        # Hidden/readonly/role rules do not depend on record values. Loading all
        # values here used to requery recipients once per row even for readonly
        # fields, and repeatedly copy the entire form schema.
        values = all_values(entity, native=native) if needs_values else {}
        for field in guarded:
            if not can_field(field, roles, edit=True) or field["config"].get("readonly"):
                item["engine_readonly_fields"] = list(
                    set(item.get("engine_readonly_fields", [])) | {field["binding"]["source"]}
                )
            if (
                not can_field(field, roles)
                or (not table or not table_field(field)) and (field["config"].get("hidden") or field["hidden_from_form"])
                or table and not table_field(field)
                or not condition(field["config"].get("visible_if"), values, fields)
            ):
                source = field["binding"]["source"]
                item["engine_hidden_fields"] = list(set(item.get("engine_hidden_fields", [])) | {source})
                for key in aliases.get(source, {source}):
                    item.pop(key, None)


def ensure_legacy_export_access(workspace, user):
    """The old fixed-column exporter cannot represent restricted field schemas."""
    from plane.db.models import EntityType
    from .entity_schema import schema_fields, role_ids, can_field
    from .access_control import has_permission

    if not has_permission(user, workspace, "Issue.View"):
        raise PermissionDenied("مجوز مشاهده کارها را ندارید.")
    entity = EntityType.objects.filter(workspace=workspace, adapter="ticket", parent__isnull=True).first()
    if entity:
        _, fields = schema_fields(entity)
        roles = role_ids(user, workspace)
        if any(
            field["binding"].get("source")
            and (not can_field(field, roles) or field["config"].get("hidden") or field["config"].get("visible_if"))
            for field in fields.values()
        ):
            raise PermissionDenied("خروجی قدیمی با محدودیت دسترسی فیلد سازگار نیست؛ دریافت این خروجی مجاز نیست.")


class EntityPolicyMixin:
    # Opt-in only for handlers whose POST body is a read query, never a mutation.
    read_only_post = False

    def dispatch(self, request, *args, **kwargs):
        from .entity_schema import schema_request_cache
        from .ticket_batch_context import ticket_write_metadata
        from uuid import uuid4

        write_token = ticket_write_metadata.set({"source": "api", "request_id": str(uuid4())})

        token = schema_request_cache.set(
            {} if request.method in {"GET", "HEAD"} or request.method == "POST" and self.read_only_post else None
        )
        try:
            if request.method in {"POST", "PUT", "PATCH", "DELETE"} and native_route(request.path, request.method):
                with transaction.atomic():
                    response = super().dispatch(request, *args, **kwargs)
                    if response.status_code >= 400:
                        transaction.set_rollback(True)
                    return response
            return super().dispatch(request, *args, **kwargs)
        finally:
            schema_request_cache.reset(token)
            ticket_write_metadata.reset(write_token)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        from .ticket_batch_context import ticket_write_metadata

        if request.user.is_authenticated:
            ticket_write_metadata.set({**(ticket_write_metadata.get() or {}), "actor_id": str(request.user.pk)})
        match = re.match(
            r"/api/(?:v1/)?workspaces/([^/]+)/(?:projects/[a-fA-F0-9-]+/)?(?:issues|tickets|tasks)/([a-fA-F0-9-]{36})(?:/|$)",
            request.path,
        )
        if match and request.user.is_authenticated:
            from django.http import Http404
            from plane.db.models import Issue
            from .task_visibility import visible_issues

            rows = Issue.objects.filter(workspace__slug=match[1], id=match[2])
            if not visible_issues(rows, request.user, match[1], request=request).exists():
                raise Http404
        profile_match = re.match(
            r"/api/(?:v1/)?workspaces/([^/]+)/user-(?:issues|activity|stats)/([a-fA-F0-9-]{36})(?:/|$)", request.path
        )
        if profile_match and request.user.is_authenticated and str(request.user.id) != profile_match[2]:
            from .access_control import has_permission

            if not has_permission(request.user, profile_match[1], "Issue.ViewAll", request=request):
                raise PermissionDenied("مجوز مشاهدهٔ کارهای دیگران را ندارید.")
        prepare_native_request(request)

    def finalize_response(self, request, response, *args, **kwargs):
        finish_native_change(request, response)
        mask_native_response(request, response)
        return super().finalize_response(request, response, *args, **kwargs)
