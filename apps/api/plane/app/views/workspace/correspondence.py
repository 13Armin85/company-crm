"""Internal request signatures, scoped by the existing entity and workflow permissions."""

from io import BytesIO

from django.db import transaction
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.html import escape
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from plane.app.services import (
    correspondence, correspondence_documents as docs, correspondence_types as definitions, workflow_actions, workflow_engine,
)
from plane.app.services.entity_records import emit, get_record, record_payload, permission, record_queryset
from plane.app.services.entity_schema import schema_fields
from plane.db.models import EntityEvent, EntityRecord, EntityType, LeaveRequest, WorkflowInstance, WorkflowVersion, Workspace
from .entity import EngineAPIView


class CorrespondenceRecordEndpoint(EngineAPIView):
    def get(self, request, slug, code, record_id):
        workspace = get_object_or_404(Workspace, slug=slug)
        entity = get_object_or_404(EntityType, workspace=workspace, code=code)
        if not correspondence.is_correspondence(entity):
            raise NotFound("این درخواست پیدا نشد.")
        row, _ = get_record(entity, request.user, record_id, request)
        signatures = EntityEvent.objects.filter(
            entity=entity, record_id=row.id, event_type="correspondence.signed"
        ).select_related("created_by").order_by("created_at")
        active = workflow_engine.instance_for(entity, row.id, active_only=True)
        latest = active or workflow_engine.instance_for(entity, row.id)
        workflow_view = workflow_engine.instance_payload(active, request.user, request) if active else None
        pinned = row.workflow_version
        start = workflow_engine.start_step(pinned.graph) if pinned else None
        start_transitions = [
            {"code": item["code"], "label": item.get("title") or item.get("label") or item["code"], "kind": item.get("kind", "advance"), "blocked": False}
            for item in workflow_engine.transitions_from(pinned.graph, start["code"])
            if item.get("code") and not item.get("auto") and item.get("kind") in {"approve", "advance"}
        ] if start and (latest is None or latest.status == "cancelled") and row.created_by_id == request.user.id else []
        step = workflow_engine.current_step(active) if active else start or {}
        submitting = not active or correspondence.can_resubmit(active)
        config = row.correspondence_settings
        template = docs.template_for(row) if config else None
        values = record_payload(entity, request.user, row, request=request)["values"]
        fields = schema_fields(entity, version=row.form_version)[1]
        summary = {fields[key]["title"]: str(value) for key, value in values.items()
                   if key in fields and fields[key]["kind"] not in {"file", "rich_text", "relation"}
                   and not fields[key]["config"].get("secret") and value is not None}
        approvals = docs.approvals(pinned.graph) if pinned else []
        receipts = list(signatures)
        slots = {}
        for receipt in receipts:
            stamp = receipt.after.get("stamp")
            if stamp:
                if stamp["slot"] == "requester":
                    slots.clear()
                if stamp["image"]:
                    slots[stamp["step"]] = stamp["person"]
        return Response({
            "approvals": [
                {"code": stage["code"], "title": stage["title"], "signer": slots.get(stage["code"])}
                for stage in approvals
            ],
            "summary": summary,
            "completed": bool(latest and latest.status == "completed"),
            "requester": workflow_engine.user_name(row.created_by) if row.created_by else "",
            "type_title": config.get("title", entity.title),
            "type": config,
            "can_attach": editable_files(row, request.user),
            "files": [docs.file_payload(item) for item in docs.assets(row)],
            "attachment_required": bool(config.get("attachment_required") or step.get("attachment_required")),
            "requires_signature": config.get("requester_signature", True) if submitting else step.get("type") == "approval",
            "template_problem": docs.problem(row) if config else "",
            "template_number": template.number if template else None,
            "step_title": step.get("title"),
            "step_type": step.get("type"),
            "record_id": str(row.id),
            "revision": row.revision,
            "is_requester": row.created_by_id == request.user.id,
            "can_resubmit": row.created_by_id == request.user.id and correspondence.can_resubmit(active),
            "form_version": str(row.form_version_id) if row.form_version_id else None,
            "workflow_version": str(row.workflow_version_id) if row.workflow_version_id else None,
            "start_transitions": start_transitions,
            "workflow": {
                "id": str(active.id),
                "revision": active.revision,
                "step": active.current_step,
                "transitions": workflow_view["actions"]["transitions"],
            } if active else None,
            "signatures": [
                {
                    "id": str(item.id),
                    "step": item.metadata.get("step"),
                    "signed": bool(item.metadata.get("signature_id")),
                    "document": item.after.get("document") or None,
                    "action": item.after.get("action") if isinstance(item.after, dict) else "",
                    "actor": workflow_engine.user_name(item.created_by) if item.created_by_id else "",
                    "at": item.created_at.isoformat(),
                    "revision": item.metadata.get("data_revision"),
                }
                for item in receipts
            ],
        })


class CorrespondenceSignEndpoint(EngineAPIView):
    def post(self, request, slug, code, record_id, action):
        workspace = get_object_or_404(Workspace, slug=slug)
        if action == "send":
            instance = correspondence.sign_and_send(workspace, request.user, code, record_id, request.data, request)
        elif action == "approve":
            instance = correspondence.sign_and_approve(workspace, request.user, code, record_id, request.data, request)
        else:
            raise NotFound("این اقدام وجود ندارد.")
        return Response({"workflow_id": str(instance.id), "status": instance.status})


class CorrespondenceListEndpoint(EngineAPIView):
    def get(self, request, slug):
        workspace = get_object_or_404(Workspace, slug=slug)
        scope = request.query_params.get("scope", "mine")
        if scope not in {"mine", "drafts", "history"}:
            raise ValidationError({"scope": "نوع فهرست معتبر نیست."})
        try:
            page = max(1, int(request.query_params.get("page", 1)))
        except (TypeError, ValueError):
            page = 1
        rows = EntityRecord.objects.filter(
            workspace=workspace,
            entity__view_settings__internal_correspondence=True,
            created_by=request.user,
            deleted_at__isnull=True,
        ).select_related("entity").order_by("-created_at", "-id")
        visible = EntityRecord.objects.none()
        for entity in definitions.entities(workspace).filter(adapter=""):
            if permission(entity, request.user, "view", request):
                visible = visible | record_queryset(entity, request.user, request)
        if scope == "history":
            rows = EntityRecord.objects.filter(workspace=workspace, id__in=visible.values("id")).select_related("entity").order_by("-created_at","-id")
        else:
            rows = rows.filter(id__in=visible.values("id"))
        signed_ids = EntityEvent.objects.filter(
            workspace=workspace, event_type="correspondence.signed"
        ).values("record_id")
        if scope == "drafts":
            rows = rows.exclude(id__in=signed_ids)
        elif scope == "history":
            finished_ids = WorkflowInstance.objects.filter(
                workspace=workspace, status__in=["completed", "cancelled"]
            ).values("record_id")
            rows = rows.filter(id__in=signed_ids).filter(id__in=finished_ids)
        leave = LeaveRequest.objects.filter(
            workspace=workspace, requester=request.user, deleted_at__isnull=True,
        ).prefetch_related("versions").order_by("-created_at", "-id")
        if scope == "history":
            from plane.app.services.leave_requests import visible_queryset
            leave = visible_queryset(request.user, workspace, request).prefetch_related("versions").order_by("-created_at","-id")
        if scope == "drafts":
            leave = leave.filter(status="draft")
        elif scope == "history":
            leave = leave.filter(status__in=["approved", "rejected", "cancelled"])
        from django.db.models import Q

        entity_filter = str(request.query_params.get("type") or "").strip()[:255]
        search = str(request.query_params.get("q") or "").strip()[:255]
        if entity_filter:
            rows = rows.filter(Q(entity__title__icontains=entity_filter) | Q(entity__code=entity_filter))
            if entity_filter not in ("leave_request", "مرخصی"):
                leave = leave.none()
        if search:
            rows = rows.filter(Q(number__icontains=search) | Q(data__title__icontains=search))
            leave = leave.filter(number__icontains=search)
        count = rows.count() + leave.count()
        exporting = request.query_params.get("export") == "xlsx"
        if exporting:
            self.require(request, workspace, "Export.Data")
            page = 1
        limit = count if exporting else page * 30
        selected = sorted(
            [*rows[:limit], *leave[:limit]], key=lambda item: (item.created_at, item.id), reverse=True,
        )[(page - 1) * 30:limit]
        ids = [row.id for row in selected if isinstance(row, EntityRecord)]
        instances = {}
        for instance in WorkflowInstance.objects.filter(workspace=workspace, record_id__in=ids).order_by("-created_at"):
            instances.setdefault(instance.record_id, instance)
        signed = set(EntityEvent.objects.filter(
            workspace=workspace, record_id__in=ids, event_type="correspondence.signed"
        ).values_list("record_id", flat=True))
        result = {
            "count": count,
            "page": page,
            "results": [self._leave_row(row) if isinstance(row, LeaveRequest) else {
                "id": str(row.id),
                "entity": row.entity.code,
                "type": row.correspondence_settings.get("title", row.entity.title),
                "requester": workflow_engine.user_name(row.created_by) if row.created_by else "",
                "step_title": workflow_engine.current_step(instances[row.id]).get("title") if row.id in instances else "",
                "title": str(row.data.get(row.entity.title_field) or row.entity.title)[:200],
                "number": row.number,
                "created_at": row.created_at.isoformat(),
                "status": instances[row.id].status if row.id in instances else "draft",
                "current_step": instances[row.id].current_step if row.id in instances else "",
                "signed": row.id in signed,
                "path": f"/entities/{row.entity.code}/{row.id}",
            } for row in selected],
        }
        if exporting:
            from openpyxl import Workbook

            book = Workbook()
            sheet = book.active
            sheet.title = "مکاتبات"
            sheet.sheet_view.rightToLeft = True
            sheet.append(["نوع مکاتبه", "عنوان", "شماره پیگیری", "درخواست‌کننده", "مرحله", "تاریخ ثبت"])
            for item in result["results"]:
                sheet.append([str(item.get(key) or "") for key in
                              ("type", "title", "number", "requester", "step_title", "created_at")])
                for cell in sheet[sheet.max_row]:
                    cell.data_type = "s"
            output = BytesIO()
            book.save(output)
            return FileResponse(BytesIO(output.getvalue()), as_attachment=True,
                                filename="correspondence.xlsx",
                                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        return Response(result)

    @staticmethod
    def _leave_row(row):
        version = row.versions.first()
        title = "مرخصی ساعتی" if version and version.mode == "hourly" else "مرخصی روزانه"
        return {
            "requester": workflow_engine.user_name(row.requester), "step_title": "",
            "id": str(row.id), "entity": "leave_request", "type": "مرخصی", "title": title,
            "number": row.number, "created_at": row.created_at.isoformat(), "status": row.status,
            "current_step": "", "signed": row.status != "draft", "path": f"/leave-requests/{row.id}",
        }


class CorrespondencePrintEndpoint(EngineAPIView):
    def get(self, request, slug, code, record_id):
        workspace = get_object_or_404(Workspace, slug=slug)
        entity = get_object_or_404(EntityType, workspace=workspace, code=code)
        if not correspondence.is_correspondence(entity):
            raise NotFound("این درخواست پیدا نشد.")
        row, _ = get_record(entity, request.user, record_id, request)
        document = docs.document(row) if row.correspondence_settings else None
        if document:
            emit(entity, request.user, "correspondence.printed", record_id=row.id, metadata={"document": str(document.id)})
            return HttpResponse(docs.documents.to_html(document.asset.read()), content_type="text/html; charset=utf-8")
        if row.correspondence_settings and docs.template_for(row):
            return HttpResponse(docs.documents.to_html(docs.filled(row, [])), content_type="text/html; charset=utf-8")
        allowed = record_payload(entity, request.user, row, request=request)["values"]
        _, fields = schema_fields(entity, row.subtype, version=row.form_version)
        receipts = list(EntityEvent.objects.filter(
            entity=entity, record_id=row.id, event_type="correspondence.signed"
        ).select_related("created_by").order_by("created_at"))
        last = receipts[-1] if receipts else None
        snapshot = last.after.get("snapshot", {}).get("data", {}) if last and isinstance(last.after, dict) else row.data
        if not isinstance(snapshot, dict):
            snapshot = {}
        instance = WorkflowInstance.objects.filter(entity=entity, record_id=row.id).order_by("-created_at").first()
        decisions = instance.decisions.select_related("actor") if instance else []
        status = {
            "running": "در جریان", "completed": "پایان‌یافته", "cancelled": "لغوشده", "error": "نیازمند بررسی"
        }.get(instance.status, "وضعیت نامشخص") if instance else "پیش‌نویس"
        values_html = "".join(
            f"<tr><th>{escape(fields[key]['title'] if key in fields else key)}</th><td>{escape(str(snapshot.get(key, '')))}</td></tr>"
            for key in allowed
        )
        signatures_html = "".join(
            f"<li>{escape(workflow_engine.user_name(item.created_by) if item.created_by_id else '')} · "
            f"{escape('ارسال' if item.after.get('action') == 'send' else 'تأیید')} · "
            f"{escape(workflow_engine.fa_moment(item.created_at, workspace))}</li>"
            for item in receipts
        )
        decisions_html = "".join(
            f"<li>{escape({'start': 'شروع', 'approve': 'تأیید', 'advance': 'ارسال', 'reject': 'رد', 'return': 'بازگشت برای اصلاح', 'end': 'پایان', 'refer': 'ارجاع', 'cancel': 'پس‌گرفتن'}.get(item.kind, 'اقدام ثبت‌شده'))} · "
            f"{escape(workflow_engine.user_name(item.actor) if item.actor_id else '')} · "
            f"{escape(workflow_engine.fa_moment(item.created_at, workspace))}"
            f"{': ' + escape(item.reason) if item.reason else ''}</li>"
            for item in decisions
        )
        html = (
            '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8">'
            '<title>چاپ مکاتبهٔ داخلی</title><style>'
            'body{font-family:Tahoma,sans-serif;margin:32px;color:#17212f;line-height:1.8}'
            'table{width:100%;border-collapse:collapse}th,td{border:1px solid #ccd3dc;padding:8px;text-align:right}'
            'th{width:30%;background:#f4f6f8}li{margin:4px 0}@media print{body{margin:16mm}}'
            '</style></head><body>'
            f'<h1>{escape(entity.title)}</h1><p>شماره: {escape(row.number)} · وضعیت: '
            f'{escape(status)}</p>'
            f'<table>{values_html}</table><h2>امضاها</h2><ol>{signatures_html}</ol>'
            f'<h2>تصمیم‌ها و دلیل‌ها</h2><ol>{decisions_html}</ol></body></html>'
        )
        emit(entity, request.user, "correspondence.printed", record_id=row.id, metadata={"confidential_access": True})
        return HttpResponse(html, content_type="text/html; charset=utf-8")


class CorrespondenceTypesEndpoint(EngineAPIView):
    def get(self, request, slug):
        workspace = self.workspace(slug)
        admin = request.query_params.get("admin") == "1"
        if admin:
            self.require(request, workspace, "FormDesigner.Access")
            self.require(request, workspace, "FormDesigner.Publish")
        types = []
        for entity in definitions.entities(workspace):
            if not admin and entity.adapter != "leave_request" and not permission(entity, request.user, "view", request):
                continue
            entry = definitions.describe(entity, admin)
            if admin or entity.is_active and entry["state"] == "active":
                entry["create"] = admin or entry["leave"] or permission(entity, request.user, "create", request)
                types.append(entry)
        if not any(item["leave"] for item in types):
            types.insert(0, {"code": "leave_request", "title": "مرخصی", "leave": True, "ready": True, "create": True})
        return Response(types)

    @transaction.atomic
    def post(self, request, slug):
        workspace = self.workspace(slug)
        self.require(request, workspace, "FormDesigner.Access")
        self.require(request, workspace, "FormDesigner.Publish")
        Workspace.objects.select_for_update().get(pk=workspace.pk)
        data = request.data
        action = data.get("action")
        actor = request.user
        if action == "create":
            self.require(request, workspace, "EntityType.Create")
            self.require(request, workspace, "Workflow.Design")
            entity = definitions.new_type(workspace, actor, data)
            return Response(definitions.describe(entity, True), status=201)
        rows = definitions.entities(workspace).select_for_update()
        if action == "sort":
            self.require(request, workspace, "EntityType.Edit")
            codes = data.get("codes")
            if not isinstance(codes, list) or set(map(str, codes)) != {row.code for row in rows} or len(codes) != len(rows):
                raise ValidationError("فهرست نوع‌ها تغییر کرده است. صفحه را تازه کنید.")
            for entity in rows:
                index = codes.index(entity.code)
                before = definitions.settings(entity)
                after = {**before, "order": index}
                entity.view_settings = {**entity.view_settings, "correspondence": after, "navigation_order": index}
                entity.save()
                emit(entity, actor, "correspondence.reordered", before=before, after=after)
            return Response({"codes": codes})
        entity = get_object_or_404(rows, code=data.get("code"))
        if entity.adapter == "leave_request":
            if action != "configure":
                raise ValidationError("قالب مرخصی را از مدیریت قالب مرخصی تغییر دهید.")
            self.require(request, workspace, "EntityType.Edit")
            previous = definitions.settings(entity)
            after = {**previous, "group": str(data.get("group", ""))[:100], "description": str(data.get("description", ""))[:3000]}
            entity.view_settings = {**entity.view_settings, "correspondence": after}
            entity.save()
            emit(entity, actor, "correspondence.updated", before=previous, after=after)
        elif action == "configure":
            self.require(request, workspace, "EntityType.Edit")
            definitions.configure(entity, actor, data)
        elif action == "publish":
            self.require(request, workspace, "Workflow.Publish")
            version = get_object_or_404(WorkflowVersion, definition__entity=entity, status="draft")
            workflow_actions.publish(workspace, actor, version.id, data)
        else:
            self.require(request, workspace, "EntityType.Edit")
            definitions.template_action(entity, actor, data, request.FILES.get("file"))
        return Response(definitions.describe(entity, True))


class CorrespondenceTemplateEndpoint(EngineAPIView):
    def get(self, request, slug, code):
        workspace = self.workspace(slug)
        self.require(request, workspace, "FormDesigner.Access")
        self.require(request, workspace, "FormDesigner.Publish")
        entity = get_object_or_404(definitions.entities(workspace), code=code, adapter="")
        if request.query_params.get("template"):
            template = docs.templates._get(workspace, request.query_params["template"], entity=entity)
            data = docs.templates.content(template)
        else:
            labels = definitions.describe(entity, True)["labels"]
            data = docs.documents.build_sample_template(list(labels), labels=labels, title=entity.title)
        return FileResponse(BytesIO(data), as_attachment=True, filename=f"{entity.code}.docx", content_type=docs.DOCX)


class CorrespondenceFileEndpoint(EngineAPIView):
    def visible(self, request, slug, code, record_id, lock=False):
        workspace = self.workspace(slug)
        entity = get_object_or_404(definitions.entities(workspace), code=code, adapter="")
        row, _ = get_record(entity, request.user, record_id, request)
        if lock:
            row = get_object_or_404(EntityRecord.objects.select_for_update(), entity=entity, id=row.id)
            if not editable_files(row, request.user):
                raise PermissionDenied("ویرایش پیوست فقط برای درخواست‌کننده در پیش‌نویس یا بازگشت برای اصلاح مجاز است.")
        return row

    def get(self, request, slug, code, record_id, file_id=None):
        row = self.visible(request, slug, code, record_id)
        if request.query_params.get("word"):
            asset = docs.document(row, file_id)
            if not asset:
                raise NotFound("نسخهٔ امضاشده در دسترس نیست.")
        else:
            asset = get_object_or_404(docs.assets(row), pk=file_id)
        emit(row.entity, request.user, "correspondence.downloaded", row.id, metadata={"file": str(asset.id)})
        return FileResponse(asset.asset.open("rb"), as_attachment=True, filename=asset.attributes["name"],
                            content_type=asset.attributes["content_type"])

    @transaction.atomic
    def post(self, request, slug, code, record_id):
        row = self.visible(request, slug, code, record_id, True)
        return Response(docs.file_payload(docs.upload(row, request.user, request.FILES.get("file"))), status=201)

    @transaction.atomic
    def delete(self, request, slug, code, record_id, file_id):
        row = self.visible(request, slug, code, record_id, True)
        asset = get_object_or_404(docs.assets(row), id=file_id)
        emit(row.entity, request.user, "correspondence.detached", row.id, before=docs.file_payload(asset))
        asset.entity_identifier = ""
        asset.save(update_fields=["entity_identifier"])
        return Response(status=204)


def editable_files(row, actor):
    instance = workflow_engine.instance_for(row.entity, row.id)
    return bool(row.correspondence_settings and row.created_by_id == actor.id
                and (instance is None or correspondence.can_resubmit(instance) or instance.status == "cancelled"))
