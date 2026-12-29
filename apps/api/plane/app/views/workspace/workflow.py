"""Workflow engine API. Views only call ``workflow_engine`` (read) and ``workflow_actions`` (write).

Every endpoint re-checks access on the server; the UI only mirrors the flags it gets.
"""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from plane.app.services import workflow_actions as actions
from plane.app.services import workflow_engine as engine
from plane.app.services.project_visibility import visible_projects
from plane.db.models import (
    EntityType,
    OrganizationRole,
    Project,
    User,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowVersion,
)
from .entity import EngineAPIView


class WorkflowBase(EngineAPIView):
    allow_record_sources = True

    def base(self, request, slug, code="Workflow.View"):
        workspace = self.workspace(slug)
        self.require(request, workspace, "Workflow.View")
        if code != "Workflow.View":
            self.require(request, workspace, code)
        return workspace

    def definition(self, workspace, definition_id):
        return get_object_or_404(
            WorkflowDefinition.objects.select_related("entity", "subtype", "workspace"),
            workspace=workspace,
            id=definition_id,
        )

    def version(self, workspace, version_id):
        return get_object_or_404(
            WorkflowVersion.objects.select_related(
                "definition__entity", "definition__subtype", "definition__workspace"
            ),
            definition__workspace=workspace,
            id=version_id,
        )

    def instance(self, workspace, instance_id):
        instance = get_object_or_404(
            WorkflowInstance.objects.select_related("version", "definition", "entity", "workspace", "subject"),
            workspace=workspace,
            id=instance_id,
        )
        from plane.app.services.project_visibility import workflow_project_visible

        if not workflow_project_visible(instance.entity, instance.record_id, self.request.user):
            raise NotFound()
        return instance

    def payload(self, request, instance):
        instance = self.instance(instance.workspace, instance.id)
        return engine.instance_payload(instance, request.user, request)


class WorkflowMetaEndpoint(WorkflowBase):
    """What the designer may choose from: existing statuses, fields, roles, people."""

    def get(self, request, slug):
        workspace = self.base(request, slug)
        code = request.query_params.get("entity")
        entities = EntityType.objects.filter(workspace=workspace, parent__isnull=True, is_active=True).order_by("title")
        result = {
            "support_matrix": engine.support_matrix(workspace),
            "projects": [
                {"id": str(row.id), "name": row.name}
                for row in visible_projects(Project.objects.filter(workspace=workspace), request.user, slug).order_by("name")
            ],
            "entities": [
                {
                    "code": row.code,
                    "title": row.title,
                    "adapter": row.adapter,
                    "internal_correspondence": row.view_settings.get("internal_correspondence") is True,
                    "subtypes": [{"code": s.code, "title": s.title} for s in row.subtypes.filter(is_active=True)],
                }
                for row in entities
                if row.adapter not in {"user", "unit", "project"}
            ],
            "step_types": engine.STEP_TYPES,
            "transition_kinds": engine.TRANSITION_KINDS,
            "assignee_types": engine.ASSIGNEE_TYPES,
            "pause_kinds": engine.PAUSE_KINDS,
            "max_auto_steps": engine.max_auto_steps(),
            "roles": [
                {"id": str(row.id), "name": row.name}
                for row in OrganizationRole.objects.filter(workspace=workspace, is_active=True).order_by("name")
            ],
            "members": [
                {"id": str(row.id), "name": engine.user_name(row)}
                for row in User.objects.filter(
                    is_active=True,
                    member_workspace__workspace=workspace,
                    member_workspace__is_active=True,
                    member_workspace__deleted_at__isnull=True,
                )
                .distinct()
                .order_by("display_name")
            ],
        }
        if code:
            from plane.app.services.entity_schema import can_field, role_ids

            entity = get_object_or_404(EntityType, workspace=workspace, code=code, parent__isnull=True)
            result["assignee_policy"] = "organizational_roles_or_users" if entity.adapter in {"leave_request", "leave"} else "general"
            subtype = entity.subtypes.filter(code=request.query_params.get("subtype")).first()
            roles = role_ids(request.user, workspace)
            fields = {code: field for code, field in engine.entity_fields(entity, subtype).items()
                      if field.get("is_active") and not field.get("config", {}).get("secret") and can_field(field, roles)}
            if "workflow_ticket_type" in fields:
                from plane.db.models import IssueType

                fields["workflow_ticket_type"]["choices"] = [
                    {"id": str(row.pk), "title": row.name}
                    for row in IssueType.objects.filter(workspace=workspace, is_active=True).order_by("name", "id")
                ]
            selected = request.query_params.get("status_field", "")
            settings = {"status_field": selected}
            result["status_field"] = selected
            result["status_fields"] = [{"code": field["code"], "title": field["title"]}
                                       for field in engine.status_fields(entity, subtype, fields)]
            result["statuses"] = engine.status_options(entity, settings, subtype) if entity.adapter or selected in fields else []
            result["fields"] = [
                {**{key: field[key] for key in ("code", "title", "kind", "lookup", "relation_entity", "choices", "is_active") if key in field},
                 "config": {key: value for key, value in field.get("config", {}).items()
                            if key in {"lookup_codes", "provider", "multiple", "depends_on", "parent_required", "readonly", "auto_number", "min", "max"}}}
                for field in fields.values()
            ]
        return Response(result)


class WorkflowDefinitionsEndpoint(WorkflowBase):
    def get(self, request, slug):
        workspace = self.base(request, slug)
        rows = WorkflowDefinition.objects.filter(workspace=workspace).select_related("entity", "subtype")
        if request.query_params.get("entity"):
            rows = rows.filter(entity__code=request.query_params["entity"])
        return Response({"results": [engine.serialize_definition(row) for row in rows]})

    def post(self, request, slug):
        workspace = self.base(request, slug, "Workflow.Design")
        definition, _ = actions.create_definition(workspace, request.user, request.data)
        return Response(engine.serialize_definition(definition), status=201)


class WorkflowDefinitionDetailEndpoint(WorkflowBase):
    def get(self, request, slug, definition_id):
        workspace = self.base(request, slug)
        return Response(engine.serialize_definition(self.definition(workspace, definition_id)))

    def patch(self, request, slug, definition_id):
        workspace = self.base(request, slug, "Workflow.Design")
        definition = actions.update_definition(workspace, request.user, definition_id, request.data)
        return Response(engine.serialize_definition(definition))


class WorkflowDraftEndpoint(WorkflowBase):
    def post(self, request, slug, definition_id):
        workspace = self.base(request, slug, "Workflow.Design")
        version = actions.new_draft(workspace, request.user, definition_id)
        return Response(engine.serialize_version(version, workspace), status=201)


class WorkflowVersionEndpoint(WorkflowBase):
    def get(self, request, slug, version_id):
        workspace = self.base(request, slug)
        return Response(engine.serialize_version(self.version(workspace, version_id), workspace))

    def put(self, request, slug, version_id):
        workspace = self.base(request, slug, "Workflow.Design")
        version = actions.save_draft(workspace, request.user, version_id, request.data)
        return Response(engine.serialize_version(version, workspace))


class WorkflowValidateEndpoint(WorkflowBase):
    def post(self, request, slug, version_id):
        workspace = self.base(request, slug, "Workflow.Design")
        version = self.version(workspace, version_id)
        graph = request.data.get("graph") if "graph" in request.data else version.graph
        issues = engine.validate_graph(version.definition, graph)
        return Response({"valid": not issues, "issues": issues})


class WorkflowSimulateEndpoint(WorkflowBase):
    """Dry run with sample values. Wrapped in a rolled-back transaction as a second guard."""

    def post(self, request, slug, version_id):
        workspace = self.base(request, slug, "Workflow.Design")
        version = self.version(workspace, version_id)
        graph = request.data.get("graph") if "graph" in request.data else version.graph
        values = request.data.get("values") if isinstance(request.data.get("values"), dict) else {}
        subject = None
        creator = request.user
        if identifier := request.data.get("ticket"):
            from uuid import UUID
            from plane.app.services.entity_records import get_record
            from plane.app.services.entity_schema import can_field, role_ids

            entity = version.definition.entity
            if entity.adapter not in {"ticket", "task"}:
                raise ValidationError({"ticket": "این گردش‌کار برای تیکت تعریف نشده است."})
            try:
                identifier = UUID(str(identifier))
            except ValueError as exc:
                raise ValidationError({"ticket": "شناسهٔ تیکت نمونه معتبر نیست."}) from exc
            row, native = get_record(entity, request.user, identifier, request)
            if version.definition.project_id and native.project_id != version.definition.project_id:
                raise ValidationError({"ticket": "تیکت نمونه باید از همین پروژه باشد."})
            if version.definition.subtype_id and (not row or row.subtype_id != version.definition.subtype_id):
                raise ValidationError({"ticket": "نوع تیکت نمونه با تعریف گردش‌کار سازگار نیست."})
            fields = engine.entity_fields(entity, row.subtype if row else version.definition.subtype)
            roles = role_ids(request.user, workspace)
            values = {
                code: value for code, value in engine.record_values(entity, row, native).items()
                if code in fields and not fields[code]["config"].get("secret") and can_field(fields[code], roles)
            }
            creator = native.created_by
            subject = engine.record_subject(entity, row, native, engine.version_settings(version))
        if request.data.get("subject"):
            subject = actions._member(workspace, request.data["subject"], "subject")
        with transaction.atomic():
            issues = engine.validate_graph(version.definition, graph)
            from_step = request.data.get("from_step")
            if not issues and from_step and (not isinstance(from_step, str) or from_step not in engine.steps_of(graph)):
                raise ValidationError({"from_step": "مرحلهٔ شروع پیش‌نمایش معتبر نیست."})
            path = [] if issues else engine.simulate(
                version.definition, graph, values, subject=subject, creator=creator, actor=request.user, from_step=from_step
            )
            transaction.set_rollback(True)
        return Response({"issues": issues, "path": path})


class WorkflowPublishEndpoint(WorkflowBase):
    def post(self, request, slug, version_id):
        workspace = self.base(request, slug, "Workflow.Publish")
        version = actions.publish(workspace, request.user, version_id, request.data)
        return Response(engine.serialize_version(version, workspace))


class WorkflowRecordEndpoint(WorkflowBase):
    """The workflow panel of one record."""

    def get(self, request, slug, entity_code, record_id):
        self.base(request, slug)
        entity = self.entity(slug, entity_code)
        instance = engine.instance_for(entity, record_id)
        source = engine.record_source(entity)
        if source is not None:
            # Records with their own source decide who may read them; they start their workflow themselves.
            _, native = engine.record_parts(entity, record_id)
            if native is None or not source.can_view(request.user, native, request):
                raise PermissionDenied("اجازهٔ مشاهدهٔ گردش‌کار این رکورد را ندارید.")
            payload = engine.instance_payload(instance, request.user, request) if instance else None
            return Response({"instance": payload, "can_start": False})
        if instance is not None:
            if not engine.can_view_instance(request.user, instance, request):
                from django.http import Http404
                from plane.app.services.entity_records import get_record

                try:
                    get_record(entity, request.user, record_id, request)
                except (Http404, PermissionDenied):
                    raise PermissionDenied("اجازهٔ مشاهدهٔ گردش‌کار این رکورد را ندارید.")
            return Response({"instance": engine.instance_payload(instance, request.user, request), "can_start": False})
        from plane.app.services.entity_records import get_record

        row, native = get_record(entity, request.user, record_id, request)
        definition = engine.definition_for(
            entity, row.subtype if row else None, project_id=getattr(native, "project_id", None)
        )
        return Response({"instance": None, "can_start": definition is not None})

    def post(self, request, slug, entity_code, record_id):
        workspace = self.base(request, slug)
        if engine.record_source(self.entity(slug, entity_code)) is not None:
            raise ValidationError("گردش‌کار این رکورد از صفحهٔ خود آن (مثلاً ثبت امضا و ارسال) شروع می‌شود.")
        instance = actions.start(workspace, request.user, entity_code, record_id, request.data, request)
        return Response({"instance": self.payload(request, instance)}, status=201)


ACTIONS = {
    "transition": lambda w, r, i: actions.transition(w, r.user, i, r.data, r),
    "reassign": lambda w, r, i: actions.reassign(w, r.user, i, r.data, r),
    "pause": lambda w, r, i: actions.pause(w, r.user, i, r.data),
    "resume": lambda w, r, i: actions.resume(w, r.user, i, r.data),
    "delay-report": lambda w, r, i: actions.delay_report(w, r.user, i, r.data),
    "extension": lambda w, r, i: actions.request_extension(w, r.user, i, r.data),
    "contact-resolve": lambda w, r, i: actions.contact_resolve(w, r.user, i, r.data, r),
    "to-standard": lambda w, r, i: actions.to_standard(w, r.user, i, r.data, r),
    "migrate": lambda w, r, i: actions.migrate(w, r.user, i, r.data, r),
    "cancel": lambda w, r, i: actions.cancel(w, r.user, i, r.data, r),
}


class WorkflowInstanceActionEndpoint(WorkflowBase):
    def post(self, request, slug, instance_id, action):
        workspace = self.base(request, slug)
        if action not in ACTIONS:
            raise NotFound("این اقدام وجود ندارد.")
        self.instance(workspace, instance_id)
        ACTIONS[action](workspace, request, instance_id)
        instance = self.instance(workspace, instance_id)
        return Response({"instance": engine.instance_payload(instance, request.user, request)})


class WorkflowMigrationPreviewEndpoint(WorkflowBase):
    def get(self, request, slug, instance_id):
        workspace = self.base(request, slug, "Workflow.Migrate")
        instance = self.instance(workspace, instance_id)
        version = WorkflowVersion.objects.filter(
            definition=instance.definition, id=request.query_params.get("version")
        ).first()
        if version is None:
            raise ValidationError({"version": "نسخهٔ مقصد پیدا نشد."})
        target_step = request.query_params.get("step")
        step_map = {instance.current_step: target_step} if target_step else None
        return Response(engine.migration_preview(instance, version, step_map))


class WorkflowExtensionDecisionEndpoint(WorkflowBase):
    def post(self, request, slug, extension_id):
        workspace = self.base(request, slug)
        extension = actions.decide_extension(workspace, request.user, extension_id, request.data, request)
        instance = self.instance(workspace, extension.step_run.instance_id)
        return Response({"instance": engine.instance_payload(instance, request.user, request)})


class WorkflowInboxEndpoint(WorkflowBase):
    def get(self, request, slug):
        workspace = self.base(request, slug)
        return Response(engine.inbox(request.user, workspace, request))


class WorkflowInstancesEndpoint(WorkflowBase):
    """Management list; errors stay visible here until someone fixes them."""

    def get(self, request, slug):
        workspace = self.base(request, slug)
        rows = WorkflowInstance.objects.filter(workspace=workspace).select_related(
            "version", "definition", "entity", "workspace", "subject"
        )
        status = request.query_params.get("status")
        can_errors = engine.can_view_error_instances(request.user, workspace)
        if status == WorkflowInstance.Status.ERROR and not can_errors:
            raise PermissionDenied("فهرست فرایندهای دارای خطا فقط برای مدیر سامانه و مدیران واحدهای سازمانی است.")
        if not can_errors:
            rows = rows.exclude(status=WorkflowInstance.Status.ERROR)
        if status:
            rows = rows.filter(status=status)
        results = []
        for instance in rows[:200]:
            if not engine.can_view_instance(request.user, instance, request):
                continue
            try:
                row, native = engine.record_parts(instance.entity, instance.record_id)
            except NotFound:
                row, native = None, None
            available = row is not None or native is not None
            results.append(
                {
                    "id": str(instance.id),
                    "entity": instance.entity.code,
                    "record_id": str(instance.record_id),
                    "record_title": engine.record_title(instance.entity, row, native) if available else "رکورد حذف شده یا در دسترس نیست",
                    "record_available": available,
                    "definition": instance.definition.title,
                    "version": instance.version.number,
                    "status": instance.status,
                    "current_step": engine.current_step(instance).get("title", instance.current_step),
                    "error_message": instance.error_message,
                }
            )
        return Response({"results": results})
