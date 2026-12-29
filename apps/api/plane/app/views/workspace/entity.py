"""Metadata administration and a schema-driven record API, scoped to a workspace."""

from copy import deepcopy
from io import BytesIO
from pathlib import PurePath
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse, FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import ValidationError, PermissionDenied, APIException
from rest_framework.response import Response

from plane.authentication.session import BaseSessionAuthentication
from plane.app.views.base import BaseAPIView
from plane.app.permissions.crm import WorkspaceScopePermission
from plane.app.services.access_control import has_permission
from plane.app.services.page_management import assert_page_deletable, page_management, with_page_dependencies
from plane.app.services.entity_schema import (
    FIELD_KINDS,
    MANDATORY_SOURCES,
    field_dict,
    bindings,
    schema_fields,
    present_schema,
    validate_layout,
    can_field,
    is_ticket_recipient_alias,
    role_ids,
)
from plane.app.services.entity_records import (
    ADAPTERS,
    base_native_rows,
    permission,
    require_action,
    native_queryset,
    record_queryset,
    get_record,
    all_values,
    record_payload,
    save_record,
    delete_record,
    references_to,
    emit,
    emit_definition,
)
from plane.app.services.entity_config import export_config, import_config, TEMPLATES, template_config
from plane.app.serializers.entity import (
    EntityTypeSerializer,
    LookupCategorySerializer,
    LookupValueSerializer,
    FieldDefinitionSerializer,
)
from plane.db.models import (
    Workspace,
    EntityType,
    EntityRecord,
    EntityEvent,
    LookupCategory,
    LookupValue,
    FieldDefinition,
    FormLayout,
    FormVersion,
    OrganizationRole,
    OrganizationUnit,
    User,
    FileAsset,
    State,
)

DEFINITIONS = {
    "entities": (EntityType, EntityTypeSerializer, "EntityType"),
    "lookups": (LookupCategory, LookupCategorySerializer, "Lookup"),
    "values": (LookupValue, LookupValueSerializer, "Lookup"),
    "fields": (FieldDefinition, FieldDefinitionSerializer, "Field"),
}


def conflict(detail):
    error = APIException(detail)
    error.status_code = 409
    raise error


def page(request):
    try:
        return max(0, int(request.query_params.get("page", 1)) - 1), min(
            100, max(1, int(request.query_params.get("page_size", 30)))
        )
    except (ValueError, TypeError):
        raise ValidationError("شماره یا اندازه صفحه معتبر نیست.")


class EngineAPIView(BaseAPIView):
    permission_classes = [WorkspaceScopePermission]
    allow_record_sources = False

    def workspace(self, slug):
        return get_object_or_404(Workspace, slug=slug)

    def entity(self, slug, code):
        if code == "task":
            code = "ticket"
        entity = get_object_or_404(
            EntityType.objects.select_related("workspace"), workspace__slug=slug, code=code, parent__isnull=True
        )
        # Workflow-only record types (leave requests) are not generic engine records.
        if entity.adapter == "leave_request" and not self.allow_record_sources:
            raise Http404()
        return entity

    def require(self, request, workspace, code):
        if not has_permission(request.user, workspace, code, request=request):
            raise PermissionDenied("مجوز انجام این عملیات را ندارید.")

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if request.method not in {"GET", "HEAD", "OPTIONS"} and isinstance(
            request.successful_authenticator, BaseSessionAuthentication
        ):
            SessionAuthentication().enforce_csrf(request)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


def definition_audit(request, workspace, action, row, before=None, after=None):
    emit_definition(workspace, request.user, action, row, before, after)


def field_referenced(workspace, code):
    from plane.db.models import SurfaceConfiguration

    if any(
        b.get("field") == code
        for definition in SurfaceConfiguration.objects.filter(workspace=workspace).values_list("definition", flat=True)
        for b in definition.get("fields", [])
    ):
        return True

    def mentions(value):
        if isinstance(value, dict):
            return (
                value.get("field") == code
                or value.get("depends_on") == code
                or any(mentions(child) for child in value.values())
            )
        return isinstance(value, list) and any(mentions(child) for child in value)

    if any(
        mentions(config)
        for config in FieldDefinition.objects.filter(workspace=workspace)
        .exclude(code=code)
        .values_list("config", flat=True)
    ):
        return True
    return any(
        b.get("field") == code
        for form in FormLayout.objects.filter(entity__workspace=workspace)
        for layout in [form.draft, *form.versions.values_list("schema", flat=True)]
        for b in bindings(layout)
    )


def lookup_used(value):
    fields = FieldDefinition.objects.filter(lookup=value.category)
    for field in fields:
        key = value.code if field.config.get("lookup_codes") else str(value.id)

        def selected(raw):
            return raw == key or isinstance(raw, list) and key in raw

        def condition_uses(rule):
            return isinstance(rule, dict) and (
                rule.get("field") == field.code
                and selected(rule.get("value"))
                or any(condition_uses(child) for child in rule.get("rules", []))
            )

        if selected(field.config.get("default")):
            return True
        for config in FieldDefinition.objects.filter(workspace=value.category.workspace).values_list(
            "config", flat=True
        ):
            if any(condition_uses(config.get(name)) for name in ("required_if", "visible_if")):
                return True
        for form in FormLayout.objects.filter(entity__workspace=value.category.workspace):
            for layout in [form.draft, *form.versions.values_list("schema", flat=True)]:
                for binding in bindings(layout):
                    if (
                        binding.get("field") == field.code
                        and selected(binding.get("default"))
                        or any(condition_uses(binding.get(name)) for name in ("required_if", "visible_if"))
                    ):
                        return True
        if (
            EntityRecord.all_objects.filter(workspace=value.category.workspace)
            .filter(Q(**{f"data__{field.code}": key}) | Q(**{f"data__{field.code}__contains": [key]}))
            .exists()
        ):
            return True
        for entity in EntityType.objects.filter(workspace=value.category.workspace, parent__isnull=True).exclude(
            adapter=""
        ):
            _, schema = schema_fields(entity)
            source = schema.get(field.code, {}).get("binding", {}).get("source")
            if source and base_native_rows(entity, include_deleted=True).filter(**{source: key}).exists():
                return True
    return False


class EngineCatalogEndpoint(EngineAPIView):
    def get(self, request, slug):
        from plane.app.services.workflow_engine import record_source

        workspace = self.workspace(slug)
        can_delete_page = has_permission(request.user, workspace, "EntityType.Delete", request=request)
        can_edit_page = has_permission(request.user, workspace, "EntityType.Edit", request=request)
        from plane.app.services.task_policy import is_workspace_administrator

        designer = (is_workspace_administrator(request.user, workspace) or has_permission(request.user, workspace, "FormDesigner.Access", request=request)) and (
            has_permission(request.user, workspace, "EntityType.View", request=request)
            or has_permission(request.user, workspace, "FormDesigner.View", request=request)
        )
        # Load every entity with its workspace and parent once; permission() reads entity.workspace.
        entities = (
            with_page_dependencies(EntityType.objects.filter(workspace=workspace))
            .exclude(code="task", parent__isnull=True)
            .select_related("workspace", "parent", "parent__workspace")
        )
        # Dedicated sources appear in the designer, never in the generic record directory.
        if not (designer and request.query_params.get("designer") == "true"):
            entities = entities.exclude(adapter="leave_request")
        entities = list(entities)
        visible = [e for e in entities if designer or permission(e.parent or e, request.user, "view", request)]
        serialized = EntityTypeSerializer(visible, many=True, context={"workspace": workspace}).data
        rows = [
            dict(
                data,
                can_create=permission(e.parent or e, request.user, "create", request),
                page_management=page_management(e, can_delete_page, can_edit_page),
                **({"design_capabilities": source.design_capabilities}
                   if (source := record_source(e.parent or e))
                   and hasattr(source, "design_capabilities") else {}),
            )
            for e, data in zip(visible, serialized)
        ]
        choices = {"priority": [], "task_status": []}
        roles = role_ids(request.user, workspace)
        # Only entities whose published form binds a choice field need their full schema.
        published = {
            form.entity_id: form.published.schema
            for form in FormLayout.objects.filter(
                entity__in=[e for e in entities if not e.parent_id], published__isnull=False
            ).select_related("published")
        }
        for entity in entities:
            if entity.parent_id or not {b.get("field") for b in bindings(published.get(entity.id, {}))} & set(choices):
                continue
            if not permission(entity, request.user, "view", request):
                continue
            _, fields = schema_fields(entity)
            for code in choices:
                field = fields.get(code)
                if field and field.get("lookup") and can_field(field, roles) and not field["config"].get("hidden"):
                    choices[code] = [
                        {
                            "id": option.code,
                            "title": option.title,
                            "color": option.color,
                            "disabled": not option.is_active or not option.category.is_active,
                        }
                        for option in LookupValue.objects.filter(
                            category__workspace=workspace, category__code=field["lookup"]
                        ).select_related("category")
                    ]
        return Response(
            {
                "entities": rows,
                "field_kinds": [{"code": key, "title": title} for key, title in FIELD_KINDS.items()],
                "templates": [{"code": key, "title": value["title"]} for key, value in TEMPLATES.items()],
                "choice_labels": choices,
            }
        )


class EnginePageEndpoint(EngineAPIView):
    @transaction.atomic
    def post(self, request, slug):
        workspace = self.workspace(slug)
        self.require(request, workspace, "EntityType.Create")
        self.require(request, workspace, "FormDesigner.Publish")
        Workspace.objects.select_for_update().get(id=workspace.id)
        if not isinstance(request.data, dict) or set(request.data) - {"code", "title", "category"}:
            raise ValidationError("فقط نام، کد و دسته‌بندی صفحه را ارسال کنید.")
        from plane.app.services.navigation import category_path, navigation_payload

        categories = [row["id"] for row in navigation_payload(request, workspace)["categories"]]
        category = request.data.get("category", "data" if "data" in categories else next(iter(categories), None))
        if category not in categories:
            raise ValidationError("دسته‌بندی صفحه معتبر نیست.")
        serializer = EntityTypeSerializer(
            data={key: value for key, value in request.data.items() if key != "category"},
            context={"workspace": workspace},
        )
        serializer.is_valid(raise_exception=True)
        entity = serializer.save(
            workspace=workspace,
            view_settings={
                "navigation_category": category,
                **({"internal_correspondence": True} if category == "correspondence" else {}),
            },
        )
        layout = {
            "tabs": [],
            "sections": [{"id": "main", "title": "اطلاعات اصلی", "columns": 2, "bindings": [{"field": "title"}]}],
        }
        validate_layout(entity, layout)
        form = FormLayout.objects.create(entity=entity, draft=layout)
        version = FormVersion.objects.create(
            layout=form, number=1, schema=deepcopy(layout), change_note="ساخت صفحه", created_by=request.user
        )
        form.published = version
        form.save(update_fields=["published", "updated_at"])
        definition_audit(request, workspace, "definition.entities.created", entity, after=dict(serializer.data))
        emit(
            entity,
            request.user,
            "definition.form_published",
            after=layout,
            metadata={"version": 1, "form_entity": entity.code},
        )
        return Response({**serializer.data, "to": category_path(category, f"/entities/{entity.code}")}, status=201)


class EngineDefinitionEndpoint(EngineAPIView):
    def scope(self, request, slug, kind, action, identifier=None):
        if kind not in DEFINITIONS:
            raise ValidationError("نوع تعریف معتبر نیست.")
        model, serializer, prefix = DEFINITIONS[kind]
        workspace = self.workspace(slug)
        if not (
            kind == "fields"
            and action == "View"
            and has_permission(request.user, workspace, "FormDesigner.View", request=request)
        ):
            self.require(request, workspace, f"{prefix}.{action}")
        if action != "View":
            Workspace.objects.select_for_update().get(id=workspace.id)
        rows = model.objects.filter(
            **({"category__workspace": workspace} if kind == "values" else {"workspace": workspace})
        )
        row = (
            get_object_or_404(rows.select_for_update() if action != "View" else rows, id=identifier)
            if identifier
            else None
        )
        return workspace, rows, row, serializer

    @transaction.atomic
    def get(self, request, slug, kind, identifier=None):
        workspace, rows, row, serializer = self.scope(request, slug, kind, "View", identifier)
        if kind == "values" and request.query_params.get("category"):
            rows = rows.filter(category_id=request.query_params["category"])
        return Response(serializer(row if row else rows, many=not bool(row), context={"workspace": workspace}).data)

    @transaction.atomic
    def post(self, request, slug, kind, identifier=None):
        workspace, _, _, serializer_type = self.scope(request, slug, kind, "Create")
        Workspace.objects.select_for_update().get(id=workspace.id)
        serializer = serializer_type(data=request.data, context={"workspace": workspace})
        serializer.is_valid(raise_exception=True)
        if kind == "values" and serializer.validated_data.get("is_default"):
            LookupValue.objects.filter(category=serializer.validated_data["category"]).update(is_default=False)
        row = serializer.save(**({} if kind == "values" else {"workspace": workspace}))
        definition_audit(request, workspace, f"definition.{kind}.created", row, after=dict(serializer.data))
        return Response(serializer.data, status=201)

    @transaction.atomic
    def patch(self, request, slug, kind, identifier):
        workspace, _, row, serializer_type = self.scope(request, slug, kind, "Edit", identifier)
        Workspace.objects.select_for_update().get(id=workspace.id)
        before = dict(serializer_type(row, context={"workspace": workspace}).data)
        serializer = serializer_type(row, data=request.data, partial=True, context={"workspace": workspace})
        serializer.is_valid(raise_exception=True)
        if kind == "values" and serializer.validated_data.get("is_default"):
            LookupValue.objects.filter(category=row.category).exclude(id=row.id).update(is_default=False)
        serializer.save()
        definition_audit(request, workspace, f"definition.{kind}.updated", row, before, dict(serializer.data))
        return Response(serializer.data)

    @transaction.atomic
    def delete(self, request, slug, kind, identifier):
        workspace, _, row, serializer_type = self.scope(request, slug, kind, "Delete", identifier)
        Workspace.objects.select_for_update().get(id=workspace.id)
        if kind == "entities":
            assert_page_deletable(row)
        if kind == "lookups" and (
            row.is_system
            or row.fields.exists()
            or any(lookup_used(value) for value in row.values.all())
            or LookupValue.objects.filter(parent__category=row).exclude(category=row).exists()
        ):
            raise ValidationError("لیست سیستمی یا دارای وابستگی حذف نمی‌شود؛ آن را غیرفعال کنید.")
        if kind == "values" and (lookup_used(row) or row.children.exists()):
            raise ValidationError("این مقدار استفاده شده یا والد مقادیر دیگر است؛ آن را غیرفعال کنید.")
        if kind == "fields":
            from plane.app.services.field_lifecycle import populated_count, assert_can_hide, detach_empty_field

            assert_can_hide(row)
            count = populated_count(row)
            if count:
                raise ValidationError(f"این فیلد در {count} رکورد داده دارد؛ به‌جای حذف، آن را از فرم مخفی کنید")
            if (
                hasattr(row, "entitynumberingrule")
                or hasattr(row, "forward_relation")
                or hasattr(row, "reverse_relation")
            ):
                raise ValidationError(
                    "این فیلد به تعریف شماره‌گذاری یا ارتباط متصل است؛ ابتدا تعریف مربوط را مدیریت کنید."
                )
            detach_empty_field(row, request.user)
        before = dict(serializer_type(row, context={"workspace": workspace}).data)
        definition_audit(request, workspace, f"definition.{kind}.deleted", row, before)
        if kind == "lookups":
            # Remove unused child values before their parent; external dependencies were checked above.
            row.values.update(parent=None)
            row.values.all().delete(soft=False)
        if kind == "entities":
            from plane.app.services.entity_issue_types import native_type_for_subtype
            from plane.db.models import Issue

            native_type = native_type_for_subtype(row, create=False)
            if native_type:
                if Issue.all_objects.filter(workspace=workspace, type=native_type).exists():
                    raise ValidationError("این زیرنوع در تیکت‌های فعلی یا تاریخی استفاده شده است؛ آن را غیرفعال کنید.")
                native_type.delete(soft=False)
            form = FormLayout.all_objects.filter(entity=row).first()
            if form:
                form.published = None
                form.save(update_fields=["published", "updated_at"])
                # all_objects uses Django's plain queryset and includes historical versions.
                FormVersion.all_objects.filter(layout=form).delete()
                form.delete(soft=False)
        row.delete(soft=False)
        return Response(status=204)


class EngineFormEndpoint(EngineAPIView):
    def form(self, request, slug, code, action):
        workspace = self.workspace(slug)
        self.require(request, workspace, action)
        entity = get_object_or_404(EntityType, workspace=workspace, code=code)
        return entity

    def get(self, request, slug, code):
        entity = self.form(request, slug, code, "FormDesigner.View")
        form = FormLayout.objects.filter(entity=entity).select_related("published").first()
        return Response(
            {
                "draft": form.draft if form else {"tabs": [], "sections": []},
                "locked_fields": sorted(
                    {(entity.parent or entity).title_field}
                    | {
                        binding["field"]
                        for binding in bindings(form.draft if form else {})
                        if binding.get("source") in MANDATORY_SOURCES.get((entity.parent or entity).adapter, set())
                    }
                ),
                "revision": form.revision if form else 0,
                "published": form.published.schema if form and form.published_id else None,
                "versions": (
                    list(form.versions.values("id", "number", "created_at", "created_by_id", "change_note"))
                    if form
                    else []
                ),
            }
        )

    @transaction.atomic
    def put(self, request, slug, code):
        entity = self.form(request, slug, code, "FormDesigner.Publish")
        EntityType.objects.select_for_update().get(id=entity.id)
        form = FormLayout.objects.select_for_update().filter(entity=entity).first()
        if request.data.get("revision") != (form.revision if form else 0):
            conflict("فرم توسط مدیر دیگری تغییر کرده است؛ دوباره بارگذاری کنید.")
        draft = validate_layout(entity, request.data.get("draft"))
        before = deepcopy(form.draft) if form else None
        if not form:
            form = FormLayout(entity=entity, draft=draft)
        else:
            form.draft, form.revision = draft, form.revision + 1
        form.save()
        emit(
            entity.parent or entity,
            request.user,
            "definition.form_draft_saved",
            before=before,
            after=draft,
            metadata={"form_entity": entity.code},
        )
        return Response({"revision": form.revision})

    @transaction.atomic
    def post(self, request, slug, code):
        entity = self.form(request, slug, code, "FormDesigner.Publish")
        EntityType.objects.select_for_update().get(id=entity.id)
        form = get_object_or_404(FormLayout.objects.select_for_update(), entity=entity)
        if request.data.get("revision") != form.revision:
            conflict("فرم تغییر کرده است؛ نسخه جدید را بررسی کنید و دوباره انتشار دهید.")
        source_version = request.data.get("rollback_version")
        snapshot = get_object_or_404(form.versions, number=source_version).schema if source_version else form.draft
        layout_snapshot = deepcopy(snapshot)
        layout_snapshot.pop("_field_snapshot", None)
        validate_layout(entity, layout_snapshot)
        version_schema = deepcopy(layout_snapshot)
        if entity.view_settings.get("internal_correspondence") is True:
            codes = {item["field"] for item in bindings(layout_snapshot)}
            version_schema["_field_snapshot"] = {
                field.code: field_dict(field)
                for field in FieldDefinition.objects.filter(workspace=entity.workspace, code__in=codes).select_related(
                    "lookup", "relation_entity"
                )
            }
        number = (form.versions.order_by("-number").values_list("number", flat=True).first() or 0) + 1
        version = FormVersion.objects.create(
            layout=form,
            number=number,
            schema=version_schema,
            change_note=str(request.data.get("change_note", ""))[:2000],
            created_by_id=request.user.id,
        )
        before = form.published.schema if form.published_id else None
        form.published, form.draft, form.revision = version, layout_snapshot, form.revision + 1
        form.save()
        emit(
            entity.parent or entity,
            request.user,
            "definition.form_rolled_back" if source_version else "definition.form_published",
            before=before,
            after=snapshot,
            metadata={"version": number, "form_entity": entity.code},
        )
        return Response({"revision": form.revision, "version": number})


class EngineSchemaEndpoint(EngineAPIView):
    def get(self, request, slug, code):
        entity = self.entity(slug, code)
        require_action(entity, request.user, "view", request)
        subtype = (
            get_object_or_404(EntityType, parent=entity, code=request.query_params["subtype"])
            if request.query_params.get("subtype")
            else None
        )
        values = {}
        row, native = None, None
        if request.query_params.get("record"):
            row, native = get_record(entity, request.user, request.query_params["record"], request)
            subtype = row.subtype if row else None
            values = all_values(entity, row, native)
        schema = present_schema(
            entity, request.user, subtype, values,
            version=row.form_version if row and entity.view_settings.get("internal_correspondence") is True else None,
            table=bool((row is not None or native is not None) and request.query_params.get("surface") == "table"),
        )
        if row is not None or native is not None:
            from plane.app.services.entity_records import record_edit_actions, field_edit_action

            actions = record_edit_actions(entity, request.user, native, request, row.id if row else None)
            for field in schema["fields"]:
                is_project = entity.adapter == "ticket" and field.get("binding", {}).get("source") == "project_id"
                initial_project = is_project and native is not None and native.project_id is None
                if initial_project:
                    # The renderer also checks this flag while editing; expose the same exception as validation.
                    field["config"]["editable_after_create"] = True
                    field["binding"]["editable_after_create"] = True
                if field["config"].get("secret"):
                    field["config"]["required"] = False
                    field["config"]["readonly"] = True
                field["config"]["readonly"] = bool(
                    field["config"].get("readonly")
                    or (field["config"].get("editable_after_create") is False and not initial_project)
                    or (is_project and native is not None and native.project_id is not None)
                    or not actions[field_edit_action(entity, field)]
                )
        # Return evaluated defaults without adding current-user values to the definition itself.
        from plane.app.services.entity_records import default_value

        request.user._engine_workspace = entity.workspace
        schema["defaults"] = {
            field["code"]: default_value(field, request.user, entity)
            for field in schema["fields"]
            if field["is_active"] and not field["config"].get("readonly")
        }
        if native is None and entity.adapter in {'ticket','task'}:
            from plane.app.services.work_status_defaults import add_project_defaults
            add_project_defaults(schema, entity.workspace)
        if entity.adapter == "ticket" and native is None:
            from plane.app.services.production_deadline import production_recipients

            schema["production_recipients"] = [str(identifier) for identifier in production_recipients(entity.workspace)]
        return Response(schema)


class EngineRecordsEndpoint(EngineAPIView):
    def get(self, request, slug, code, identifier=None):
        entity = self.entity(slug, code)
        require_action(entity, request.user, "view", request)
        if identifier:
            row, native = get_record(entity, request.user, identifier, request)
            return Response(record_payload(entity, request.user, row, native, request))
        offset, size = page(request)
        query = request.query_params.get("search", "")[:200]
        _, fields = schema_fields(entity)
        roles = role_ids(request.user, entity.workspace)
        searchable = {
            key: field
            for key, field in fields.items()
            if field["searchable"] and can_field(field, roles) and not field["config"].get("hidden")
        }
        if entity.adapter:
            rows = native_queryset(entity, request.user, request)
            if query:
                predicate = Q(pk__in=[])
                for key, field in searchable.items():
                    source = field["binding"].get("source")
                    if source and field["kind"] in {"short_text", "long_text", "rich_text"}:
                        predicate |= Q(**{f"{source}__icontains": query})
                    elif not source:
                        predicate |= Q(
                            id__in=EntityRecord.objects.filter(
                                entity=entity, **{f"data__{key}__icontains": query}
                            ).values("source_id")
                        )
                rows = rows.filter(predicate)
            count = rows.count()
            natives = list(rows.order_by("-created_at", "id")[offset * size : (offset + 1) * size])
            sidecars = {
                r.source_id: r
                for r in EntityRecord.objects.filter(
                    entity=entity, source_id__in=[n.id for n in natives]
                ).select_related("subtype")
            }
            results = [record_payload(entity, request.user, sidecars.get(n.id), n, request) for n in natives]
        else:
            rows = record_queryset(entity, request.user, request).select_related("subtype")
            if query:
                predicate = Q(pk__in=[])
                for key in searchable:
                    predicate |= Q(**{f"data__{key}__icontains": query})
                rows = rows.filter(predicate)
            count = rows.count()
            results = [
                record_payload(entity, request.user, r, request=request)
                for r in rows.order_by("-created_at", "id")[offset * size : (offset + 1) * size]
            ]
        return Response({"results": results, "count": count, "page": offset + 1, "page_size": size})

    def post(self, request, slug, code):
        return Response(save_record(self.entity(slug, code), request.user, request.data, request), status=201)

    def patch(self, request, slug, code, identifier):
        entity = self.entity(slug, code)
        if "is_active" in request.data:
            if type(request.data["is_active"]) is not bool:
                raise ValidationError("وضعیت فعالیت باید بله/خیر باشد.")
            delete_record(
                entity,
                request.user,
                identifier,
                request,
                deactivate=not bool(request.data["is_active"]),
                confirm=request.data.get("confirm_relations") is True,
            )
            return Response({"is_active": bool(request.data["is_active"])})
        return Response(save_record(entity, request.user, request.data, request, identifier))

    def delete(self, request, slug, code, identifier):
        delete_record(
            self.entity(slug, code),
            request.user,
            identifier,
            request,
            confirm=request.query_params.get("confirm_relations") == "true",
        )
        return Response(status=204)


class EngineOptionsEndpoint(EngineAPIView):
    def get(self, request, slug, field_code, code=None):
        from plane.app.services.entity_view_export import status_label

        condition_picker = code is None
        record = None
        native_record = None
        entity = None
        if condition_picker:
            workspace = self.workspace(slug)
            if not has_permission(request.user, workspace, "FormDesigner.View", request=request):
                self.require(request, workspace, "Field.View")
            fields = {}
            field = None
        else:
            entity = self.entity(slug, code)
            workspace = entity.workspace
            require_action(entity, request.user, "view", request)
            subtype = EntityType.objects.filter(parent=entity, code=request.query_params.get("subtype")).first()
            if request.query_params.get("record"):
                record, native_record = get_record(entity, request.user, request.query_params["record"], request)
                subtype = record.subtype if record else subtype
            _, fields = schema_fields(
                entity, subtype,
                version=record.form_version if record and entity.view_settings.get("internal_correspondence") is True else None,
            )
            field = fields.get(field_code)
        if condition_picker or request.query_params.get("library") == "true":
            if not condition_picker:
                self.require(request, workspace, "Field.View")
            field = field_dict(
                get_object_or_404(
                    FieldDefinition.objects.select_related("lookup", "relation_entity"),
                    workspace=workspace,
                    code=field_code,
                )
            )
            field["binding"] = {}
            if entity:
                from plane.app.services.relation_dependencies import configure_relation_dependencies

                configure_relation_dependencies(entity, {**fields, field_code: field})
        from plane.app.services.entity_schema import table_field

        table = (
            request.query_params.get("surface") == "table"
            and (record is not None or native_record is not None)
            and field and table_field(field)
        )
        if (
            not field or not can_field(field, role_ids(request.user, workspace))
            or not table and (field["config"].get("hidden") or field["hidden_from_form"])
        ):
            raise PermissionDenied("مجوز مشاهده این فیلد را ندارید.")
        query, (offset, size) = request.query_params.get("search", "")[:200], page(request)
        selected = [item for item in request.query_params.get("selected", "").split(",") if item][:100]
        resolving = request.query_params.get("resolve") == "true" and bool(selected)
        config, kind = field["config"], field["kind"]
        if condition_picker and resolving and not config.get("lookup_codes"):
            provider = config.get("provider")
            if provider not in {"work_states", "project_states"}:
                valid_ids = []
                for item in selected:
                    try:
                        valid_ids.append(str(UUID(item)))
                    except ValueError:
                        continue
                if not valid_ids:
                    return Response({"results": [], "count": 0, "page": offset + 1})
                selected = valid_ids
        is_status = field_code in {"status", "task_status", "ticket_state", "state_id"} or field["title"] == "وضعیت"
        if field.get("lookup") and config.get("provider") not in {"project_states", "work_states"}:
            rows = LookupValue.objects.filter(category__workspace=workspace, category__code=field["lookup"])
            rows = rows.filter(
                Q(is_active=True, category__is_active=True)
                | Q(**({"code__in": selected} if config.get("lookup_codes") else {"id__in": selected}))
                if selected
                else Q(is_active=True, category__is_active=True)
            )
            if resolving:
                rows = rows.filter(**({"code__in": selected} if config.get("lookup_codes") else {"id__in": selected}))
            if request.query_params.get("parent"):
                parent = request.query_params["parent"]
                parent_field = FieldDefinition.objects.filter(
                    workspace=entity.workspace, code=config.get("depends_on")
                ).first()
                if parent_field and parent_field.config.get("lookup_codes"):
                    rows = rows.filter(parent__category_id=parent_field.lookup_id, parent__code=parent)
                else:
                    rows = rows.filter(parent_id=parent)
            elif config.get("depends_on") and not resolving and not condition_picker:
                rows = rows.none()
            rows = rows.filter(title__icontains=query)
            count = rows.count()
            result = [
                {
                    "id": r.code if config.get("lookup_codes") else str(r.id),
                    "title": status_label(r.title) if is_status else r.title,
                    "color": r.color,
                    "disabled": not r.is_active,
                }
                for r in rows[offset * size : (offset + 1) * size]
            ]
        elif config.get("provider") in {"project_states", "work_states"}:
            from plane.app.services.project_visibility import visible_projects
            from plane.db.models import Project

            project = request.query_params.get("parent")
            dependency = config.get("depends_on", "project")
            if entity is not None and entity.adapter in {"ticket", "task"} and field["binding"].get("source") == "work_status" and fields.get(dependency, {}).get("binding", {}).get("source") != "project_id":
                project = getattr(native_record, "project_id", None)
            if (
                native_record is not None
                and entity is not None
                and "parent" not in request.query_params
                and entity.adapter in {"ticket", "task"}
            ):
                project = getattr(native_record, "project_id", None)
            if request.query_params.get("record_scope") == "true":
                if native_record is None or entity.adapter not in {"ticket", "task"}:
                    raise ValidationError({"record": "برای انتخاب وضعیت، یک کار قابل مشاهده مشخص کنید."})
                project = getattr(native_record, "project_id", None)
            if condition_picker or (not project and config.get("provider") == "work_states"):
                rows = LookupValue.objects.filter(
                    category__workspace=workspace,
                    category__code="task-status",
                    title__icontains=query,
                )
                if resolving:
                    rows = rows.filter(code__in=selected)
                else:
                    rows = rows.filter(is_active=True)
                result = [
                    {"id": row.code, "code": row.code, "title": status_label(row.title), "color": row.color}
                    for row in rows.order_by("position", "id")[offset * size : (offset + 1) * size]
                ]
                count = rows.count()
                if condition_picker and resolving and has_permission(request.user, workspace, "Project.View", request=request):
                    identifiers = []
                    for item in selected:
                        try:
                            identifiers.append(UUID(item))
                        except ValueError:
                            continue
                    if identifiers:
                        projects = visible_projects(Project.objects.filter(workspace=workspace), request.user, slug)
                        states = State.objects.filter(pk__in=identifiers, project_id__in=projects.values("id"))
                        historical = [
                            {"id": str(state.pk), "title": status_label(state.name), "color": state.color}
                            for state in states
                        ]
                        result.extend(historical)
                        count += len(historical)
                return Response(
                    {
                        "results": result,
                        "count": count,
                        "page": offset + 1,
                    }
                )
            allowed = visible_projects(Project.objects.filter(workspace=entity.workspace), request.user, slug)
            rows = (
                State.objects.filter(project_id=project, project_id__in=allowed.values("id"), name__icontains=query)
                if project
                else State.objects.none()
            )
            if resolving:
                rows = rows.filter(id__in=selected)
            count, result = (
                rows.count(),
                [
                    {"id": str(r.id), "code": r.semantic_code, "title": status_label(r.name), "color": r.color}
                    for r in rows[offset * size : (offset + 1) * size]
                ],
            )
        elif kind == "relation":
            target = get_object_or_404(EntityType, workspace=workspace, code=field["relation_entity"])
            from plane.app.services.relation_choices import reference_rows

            rows = reference_rows(target, request.user, field, request)
            from plane.app.services.relation_dependencies import project_scoped_rows

            if entity:
                rows = project_scoped_rows(entity, request.user, field, rows, request.query_params.get("parent"), request)
            if resolving:
                rows = rows.filter(id__in=selected)
            elif not target.adapter:
                # Deactivated targets stay visible only as already-selected values.
                rows = rows.filter(Q(is_active=True) | Q(id__in=selected))
            exclude = request.query_params.get("exclude")
            if exclude and entity and target.id == entity.id:
                try:
                    rows = rows.exclude(id=UUID(exclude))
                except ValueError:
                    raise ValidationError("شناسه رکورد مستثنا معتبر نیست.")
            if request.query_params.get("filter"):
                import json as _json
                from plane.app.services.entity_query import EntityQuery

                try:
                    node = _json.loads(request.query_params["filter"])
                except ValueError:
                    raise ValidationError("فیلتر گزینه‌ها معتبر نیست.")
                scoped = EntityQuery(target, request.user, request)
                predicate = scoped.predicate(node)  # annotates scoped.rows first
                matching = scoped.rows.filter(predicate)
                rows = rows.filter(id__in=matching.values("source_id" if target.adapter else "id"))
            title_allowed = present_schema(target, request.user)["fields"]
            if target.title_field not in {
                f["code"] for f in title_allowed if not f["config"].get("hidden") and not f["config"].get("visible_if")
            }:
                rows = rows.none()
            if target.adapter:
                title_source = {"user": "display_name", "unit": "title", "leave": "reason"}.get(target.adapter, "name")
                rows = rows.filter(**{title_source + "__icontains": query})
            else:
                rows = rows.filter(**{f"data__{target.title_field}__icontains": query})
            count, result = rows.count(), []
            for r in rows.order_by("-created_at", "id")[offset * size : (offset + 1) * size]:
                if config.get("reference_scope") == "workspace" and not target.adapter:
                    payload = {
                        "id": str(r.pk),
                        "title": str((r.data or {}).get(target.title_field) or r.number),
                        "is_active": r.is_active,
                    }
                else:
                    payload = (
                        record_payload(target, request.user, native=r, request=request)
                        if target.adapter
                        else record_payload(target, request.user, r, request=request)
                    )
                result.append(
                    {
                        "id": payload["id"],
                        "title": payload["title"],
                        **({"disabled": True, "inactive": True} if not payload["is_active"] else {}),
                    }
                )
            return Response(
                {
                    "results": result,
                    "count": count,
                    "page": offset + 1,
                    "can_create": not condition_picker and permission(target, request.user, "create", request),
                }
            )
        else:
            model = {"user": User, "unit": OrganizationUnit, "role": OrganizationRole}.get(kind)
            if not model:
                return Response({"results": [], "count": 0})
            rows = (
                User.objects.filter(
                    member_workspace__workspace=workspace,
                    member_workspace__is_active=True,
                    member_workspace__deleted_at__isnull=True,
                    is_active=True,
                ).filter(
                    Q(display_name__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query)
                )
                if kind == "user"
                else model.objects.filter(
                    workspace=workspace,
                    is_active=True,
                    **{("name" if kind == "role" else "title") + "__icontains": query},
                )
            )
            if kind == "user" and entity and entity.adapter == "project" and field.get("binding", {}).get("source") == "project_lead_id":
                from plane.app.services.project_responsibility import eligible_project_managers

                rows = rows.filter(id__in=eligible_project_managers(entity.workspace, native_record.pk).values("id")) if native_record else rows.none()
            if resolving:
                rows = rows.filter(id__in=selected)
            if (
                kind == "user"
                and entity
                and entity.adapter == "ticket"
                and (field_code == "ticket_assignees" or is_ticket_recipient_alias(entity, field))
                and request.query_params.get("parent")
            ):
                from plane.db.models import ProjectMember

                rows = rows.filter(
                    id__in=ProjectMember.objects.filter(
                        workspace=entity.workspace,
                        project_id=request.query_params["parent"],
                        is_active=True,
                        role__gte=15,
                    ).values("member_id")
                )
            count = rows.distinct().count()
            from plane.app.services.user_labels import user_label

            result = [
                {
                    "id": str(r.id),
                    "title": (
                        user_label(r)
                        if kind == "user"
                        else r.name if kind == "role" else r.title
                    ),
                }
                for r in rows.distinct().order_by("id")[offset * size : (offset + 1) * size]
            ]
        return Response({"results": result, "count": count, "page": offset + 1})


class EngineRelationsEndpoint(EngineAPIView):
    def get(self, request, slug, code, identifier):
        entity = self.entity(slug, code)
        get_record(entity, request.user, identifier, request)
        results = []
        for source, field, source_id in references_to(entity, identifier):
            if not permission(source, request.user, "view", request):
                continue
            try:
                row, native = get_record(source, request.user, source_id, request)
            except Exception as exc:
                from django.http import Http404

                if isinstance(exc, Http404):
                    continue
                raise
            _, fields = schema_fields(source, row.subtype if row else None)
            definition = fields.get(field.code)
            if (
                not definition
                or not can_field(definition, role_ids(request.user, entity.workspace))
                or definition["config"].get("hidden")
            ):
                continue
            payload = record_payload(source, request.user, row, native, request)
            if field.code not in payload["values"]:
                continue
            results.append(payload)
            if len(results) >= 100:
                break
        return Response({"results": results})


class EngineConfigEndpoint(EngineAPIView):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        self.require(request, workspace, "Config.Export")
        return Response(export_config(workspace))

    def post(self, request, slug):
        workspace = self.workspace(slug)
        self.require(request, workspace, "Config.Import")
        self.require(request, workspace, "FormDesigner.Publish")
        upload = request.FILES.get("file")
        if upload:
            import json

            if upload.size > 32 * 1024 * 1024:
                raise ValidationError("فایل پیکربندی حداکثر سی‌ودو مگابایت است.")
            try:
                return Response(import_config(workspace, request.user, json.load(upload)))
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValidationError("فایل پیکربندی JSON معتبر نیست.") from exc
        config = (
            template_config(workspace, request.data["template"])
            if request.data.get("template")
            else request.data.get("config")
        )
        return Response(import_config(workspace, request.user, config))


class EngineLookupExcelEndpoint(EngineAPIView):
    def get(self, request, slug, identifier):
        workspace = self.workspace(slug)
        self.require(request, workspace, "Lookup.View")
        category = get_object_or_404(LookupCategory, workspace=workspace, id=identifier)
        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.append(
            ["code", "title", "color", "icon", "position", "is_default", "is_active", "parent_category", "parent_code"]
        )
        for row in category.values.select_related("parent", "parent__category"):
            data = [
                row.code,
                row.title,
                row.color,
                row.icon,
                row.position,
                row.is_default,
                row.is_active,
                row.parent.category.code if row.parent_id else "",
                row.parent.code if row.parent_id else "",
            ]
            sheet.append(
                [
                    ("'" + value) if isinstance(value, str) and value.startswith(("=", "+", "-", "@")) else value
                    for value in data
                ]
            )
        stream = BytesIO()
        book.save(stream)
        response = HttpResponse(
            stream.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        response["Content-Disposition"] = f'attachment; filename="{category.code}.xlsx"'
        return response

    @transaction.atomic
    def post(self, request, slug, identifier):
        workspace = self.workspace(slug)
        self.require(request, workspace, "Lookup.Create")
        self.require(request, workspace, "Lookup.Edit")
        category = get_object_or_404(LookupCategory.objects.select_for_update(), workspace=workspace, id=identifier)
        upload = request.FILES.get("file")
        if not upload or upload.size > 5 * 1024 * 1024:
            raise ValidationError("یک فایل Excel با حجم حداکثر پنج مگابایت انتخاب کنید.")
        from openpyxl import load_workbook

        try:
            import zipfile

            with zipfile.ZipFile(upload) as archive:
                if sum(info.file_size for info in archive.infolist()) > 50 * 1024 * 1024:
                    raise ValueError()
            upload.seek(0)
            book = load_workbook(upload, read_only=True, data_only=False)
            rows = iter(book.active.iter_rows(values_only=True))
            headers = list(next(rows))
            if headers[:2] != ["code", "title"]:
                raise ValueError()
            items = []
            for index, row in enumerate(rows, 2):
                if index > 10002:
                    raise ValueError()
                if not any(value is not None for value in row):
                    continue
                item = dict(zip(headers, row))
                item = {key: value for key, value in item.items() if value is not None}
                if any(isinstance(value, str) and value.startswith("=") for value in item.values()):
                    raise ValidationError({str(index): "فرمول در فایل ورودی پذیرفته نیست."})
                item["category"] = category.code
                item["_source_row"] = index
                parent_code = item.pop("parent_code", None)
                parent_category = item.pop("parent_category", None)
                item["parent"] = [parent_category or category.code, parent_code] if parent_code else None
                items.append(item)
        except ValidationError:
            raise
        except Exception as exc:
            raise ValidationError("فایل Excel معتبر نیست یا از محدودیت اندازه/تعداد ردیف بیشتر است.") from exc
        config = {"format": "crm-engine", "version": 1, "values": items}
        result = import_config(workspace, request.user, config)
        definition_audit(request, workspace, "definition.lookup_excel_imported", category, after=result)
        return Response(result)


class EngineLookupOrderEndpoint(EngineAPIView):
    @transaction.atomic
    def post(self, request, slug, identifier):
        workspace = self.workspace(slug)
        self.require(request, workspace, "Lookup.Edit")
        Workspace.objects.select_for_update().get(id=workspace.id)
        category = get_object_or_404(LookupCategory.objects.select_for_update(), workspace=workspace, id=identifier)
        ids = request.data.get("ids")
        if not isinstance(ids, list) or len(ids) > 10000 or len(ids) != len(set(map(str, ids))):
            raise ValidationError("ترتیب باید شامل شناسه‌های یکتا باشد.")
        rows = list(category.values.all())
        if {str(row.id) for row in rows} != set(ids):
            raise ValidationError("ترتیب باید تمام مقادیر همین لیست را شامل شود.")
        old = [str(row.id) for row in rows]
        positions = {identifier: index for index, identifier in enumerate(ids)}
        for row in rows:
            row.position = positions[str(row.id)]
        LookupValue.objects.bulk_update(rows, ["position"])
        definition_audit(request, workspace, "definition.lookup_reordered", category, before=old, after=ids)
        return Response({"ids": ids})


class EngineFileEndpoint(EngineAPIView):
    def post(self, request, slug, code, field_code):
        entity = self.entity(slug, code)
        if not (
            permission(entity, request.user, "create", request) or permission(entity, request.user, "edit", request)
        ):
            raise PermissionDenied()
        _, fields = schema_fields(
            entity, EntityType.objects.filter(parent=entity, code=request.data.get("subtype")).first()
        )
        field = fields.get(field_code)
        if (
            not field
            or field["kind"] != "file"
            or not can_field(field, role_ids(request.user, entity.workspace), edit=True)
            or not field["is_active"]
            or field["config"].get("hidden")
            or field["config"].get("readonly")
        ):
            raise PermissionDenied()
        upload = request.FILES.get("file")
        config = field["config"]
        if not upload or upload.size > min(config.get("max_file_size", 5 * 1024 * 1024), settings.FILE_SIZE_LIMIT):
            raise ValidationError("فایل انتخاب نشده یا حجم آن بیش از حد مجاز است.")
        extension = PurePath(upload.name).suffix.lower().lstrip(".")
        if config.get("extensions") and extension not in config["extensions"]:
            raise ValidationError("نوع فایل مجاز نیست.")
        asset = FileAsset.objects.create(
            workspace=entity.workspace,
            user=request.user,
            asset=upload,
            entity_type="CRM_FIELD",
            entity_identifier="",
            size=upload.size,
            is_uploaded=True,
            attributes={
                "entity": entity.code,
                "field": field_code,
                "name": PurePath(upload.name).name,
                "content_type": upload.content_type,
            },
        )
        return Response({"id": str(asset.id), "title": asset.attributes["name"]}, status=201)

    def get(self, request, slug, code, field_code, identifier):
        entity = self.entity(slug, code)
        require_action(entity, request.user, "view", request)
        asset = get_object_or_404(
            FileAsset,
            workspace=entity.workspace,
            id=identifier,
            entity_type__in=["CRM_FIELD", "CRM_FIELD_DEFAULT"],
            is_uploaded=True,
            attributes__field=field_code,
        )
        allowed = False
        record_id = request.query_params.get("record") or asset.entity_identifier
        if record_id:
            row, native = get_record(entity, request.user, record_id, request)
            payload = record_payload(entity, request.user, row, native, request)
            allowed = str(asset.id) in (payload["values"].get(field_code) or [])
        elif asset.entity_type == "CRM_FIELD_DEFAULT":
            subtype = EntityType.objects.filter(parent=entity, code=request.query_params.get("subtype")).first()
            field = next(
                (
                    item
                    for item in present_schema(entity, request.user, subtype)["fields"]
                    if item["code"] == field_code
                ),
                None,
            )
            allowed = bool(
                field
                and isinstance(field["config"].get("default"), list)
                and str(asset.id) in field["config"]["default"]
            )
        else:
            allowed = asset.user_id == request.user.id and asset.attributes.get("field") == field_code
        if not allowed:
            raise PermissionDenied()
        return FileResponse(
            asset.asset.open("rb"),
            as_attachment=True,
            filename=asset.attributes.get("name", "file"),
            content_type="application/octet-stream",
        )


class EngineDefaultFileEndpoint(EngineAPIView):
    def field(self, request, slug, identifier, edit=False):
        workspace = self.workspace(slug)
        if not (
            has_permission(request.user, workspace, "FormDesigner.Publish", request=request)
            or has_permission(request.user, workspace, "Field.Edit" if edit else "Field.View", request=request)
        ):
            raise PermissionDenied()
        return get_object_or_404(FieldDefinition, workspace=workspace, id=identifier, kind="file", is_active=True)

    def post(self, request, slug, identifier):
        from plane.app.services.entity_files import default_asset

        field = self.field(request, slug, identifier, edit=True)
        upload = request.FILES.get("file")
        if not upload or upload.size > min(
            field.config.get("max_file_size", 5 * 1024 * 1024), settings.FILE_SIZE_LIMIT
        ):
            raise ValidationError("یک فایل در محدوده حجم مجاز انتخاب کنید.")
        asset = default_asset(
            field.workspace, request.user, field.code, field.config, upload.read(), upload.name, upload.content_type
        )
        return Response({"id": str(asset.id), "title": asset.attributes["name"]}, status=201)

    def get(self, request, slug, identifier, asset_id):
        field = self.field(request, slug, identifier)
        asset = get_object_or_404(
            FileAsset,
            workspace=field.workspace,
            id=asset_id,
            entity_type="CRM_FIELD_DEFAULT",
            attributes__field=field.code,
        )
        return FileResponse(
            asset.asset.open("rb"),
            as_attachment=True,
            filename=asset.attributes["name"],
            content_type="application/octet-stream",
        )


class EngineEventsEndpoint(EngineAPIView):
    def get(self, request, slug, code=None, identifier=None):
        workspace = self.workspace(slug)
        rows = EntityEvent.objects.filter(workspace=workspace).select_related("created_by")
        permitted = None
        if code and identifier:
            entity = self.entity(slug, code)
            row, native = get_record(entity, request.user, identifier, request)
            permitted = set(record_payload(entity, request.user, row, native, request)["values"])
            rows = rows.filter(entity=entity, record_id=identifier)
        else:
            self.require(request, workspace, "EntityType.View")
            rows = rows.filter(record_id__isnull=True)
            # Definition auditing must not become a second route to private views/files.
            private_view = Q(metadata__definition_type="issueview") & (
                Q(before__visibility="personal") | Q(after__visibility="personal")
            )
            rows = rows.exclude(private_view & ~Q(created_by=request.user))
            rows = rows.exclude(Q(metadata__definition_type="entityviewexport") & ~Q(created_by=request.user))
            if not has_permission(request.user, workspace, "View.Official.Manage", request=request):
                rows = rows.exclude(Q(metadata__definition_type="issueview") & ~Q(created_by=request.user))
        offset, size = page(request)
        result = []
        view_entities = {}
        for event in rows[offset * size : (offset + 1) * size]:
            if permitted is not None and event.field and event.field not in permitted:
                continue
            before, after = event.before, event.after
            if permitted is None and event.event_type.startswith("view."):
                from plane.app.services.entity_views import redact_definition, presentation
                from plane.db.models import IssueView

                key = (event.metadata.get("definition_type"), event.metadata.get("definition_id"))
                if key not in view_entities:
                    if key[0] == "issueview":
                        view = (
                            IssueView.all_objects.filter(workspace=workspace, id=key[1])
                            .select_related("engine_entity__workspace")
                            .first()
                        )
                        view_entities[key] = view.engine_entity if view else None
                    elif key[0] == "entitytype":
                        view_entities[key] = (
                            EntityType.objects.filter(workspace=workspace, id=key[1])
                            .select_related("workspace")
                            .first()
                        )
                    else:
                        view_entities[key] = None
                target = view_entities[key]

                def redact_view_event(value):
                    if not isinstance(value, dict):
                        return value
                    if key[0] == "entitytype" and target:
                        try:
                            return presentation(target, request.user, request, settings=value)
                        except PermissionDenied:
                            return None
                    if "definition" in value:
                        if not target:
                            return None
                        try:
                            return {
                                **value,
                                "definition": redact_definition(target, request.user, value["definition"], request),
                            }
                        except (PermissionDenied, Http404):
                            return None
                    return value

                before, after = redact_view_event(before), redact_view_event(after)
            if permitted is not None and not event.field:
                before = (
                    {k: v for k, v in (before or {}).items() if k in permitted} if isinstance(before, dict) else None
                )
                after = {k: v for k, v in (after or {}).items() if k in permitted} if isinstance(after, dict) else None
            result.append(
                {
                    "id": str(event.id),
                    "type": event.event_type,
                    "field": event.field,
                    "before": before,
                    "after": after,
                    "actor": event.created_by.display_name if event.created_by else "سیستم",
                    "at": event.created_at,
                    "metadata": event.metadata,
                }
            )
        return Response({"results": result, "count": rows.count()})
