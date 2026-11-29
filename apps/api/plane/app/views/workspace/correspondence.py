"""Internal request signatures, scoped by the existing entity and workflow permissions."""

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils.html import escape
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from plane.app.services import correspondence, workflow_engine
from plane.app.services.entity_records import emit, get_record, record_payload
from plane.app.services.entity_schema import schema_fields
from plane.db.models import EntityEvent, EntityRecord, EntityType, LeaveRequest, WorkflowInstance, Workspace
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
        return Response({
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
                    "action": item.after.get("action") if isinstance(item.after, dict) else "",
                    "actor": workflow_engine.user_name(item.created_by) if item.created_by_id else "",
                    "at": item.created_at.isoformat(),
                    "revision": item.metadata.get("data_revision"),
                }
                for item in signatures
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
        if scope == "drafts":
            leave = leave.filter(status="draft")
        elif scope == "history":
            leave = leave.filter(status__in=["approved", "rejected", "cancelled"])
        count = rows.count() + leave.count()
        limit = page * 30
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
        return Response({
            "count": count,
            "page": page,
            "results": [self._leave_row(row) if isinstance(row, LeaveRequest) else {
                "id": str(row.id),
                "entity": row.entity.code,
                "type": row.entity.title,
                "title": str(row.data.get(row.entity.title_field) or row.entity.title)[:200],
                "number": row.number,
                "created_at": row.created_at.isoformat(),
                "status": instances[row.id].status if row.id in instances else "draft",
                "current_step": instances[row.id].current_step if row.id in instances else "",
                "signed": row.id in signed,
                "path": f"/entities/{row.entity.code}/{row.id}",
            } for row in selected],
        })

    @staticmethod
    def _leave_row(row):
        version = row.versions.first()
        title = "مرخصی ساعتی" if version and version.mode == "hourly" else "مرخصی روزانه"
        return {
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
