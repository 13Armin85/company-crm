"""Explicit, version-bound signatures for configured internal request records.

The form data remains in EntityRecord; the path and decisions remain in the
workflow engine. EntityEvent is the immutable receipt for every signing action.
"""

import hashlib
import json

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError

from plane.db.models import EntityEvent, EntityRecord, EntityType
from . import correspondence_documents as docs, signatures, workflow_actions, workflow_engine
from .crm_notifications import notify_members
from .entity_records import emit, get_record


def is_correspondence(entity):
    return not entity.adapter and entity.view_settings.get("internal_correspondence") is True


def _record(workspace, actor, code, record_id, request):
    entity = get_object_or_404(EntityType, workspace=workspace, code=code, parent__isnull=True)
    if not is_correspondence(entity):
        raise ValidationError("این رکورد از نوع مکاتبات داخلی نیست.")
    visible, _ = get_record(entity, actor, record_id, request)
    row = EntityRecord.objects.select_for_update().get(id=visible.id)
    if not row.is_active:
        raise ValidationError("درخواست غیرفعال است و امکان امضا ندارد.")
    if row.form_version_id is None:
        raise ValidationError("فرم این نوع درخواست هنوز منتشر نشده است؛ از مدیر بخواهید نسخهٔ فرم را منتشر کند.")
    if row.workflow_version_id is None:
        raise ValidationError("برای این درخواست نسخهٔ گردش‌کار ثبت نشده است؛ درخواست جدیدی بسازید.")
    return entity, row


def _signature(workspace, actor):
    image = signatures.current(workspace, actor)
    if image is None:
        raise ValidationError("تصویر امضای شما ثبت نشده است؛ از مسئول مجاز بخواهید آن را بارگذاری کند.")
    if not image.has_consent:
        raise ValidationError("برای استفاده از تصویر امضا، ابتدا اجازهٔ درج آن را در پروفایل خود ثبت کنید.")
    return image


def _signing_image(row, actor, required):
    if not required:
        return None
    if row.correspondence_settings and (message := docs.problem(row)):
        raise ValidationError({"template": message})
    return _signature(row.workspace, actor)


def can_resubmit(instance):
    if instance is None or instance.status != "running":
        return False
    last = instance.decisions.order_by("-created_at", "-id").first()
    return bool(last and last.kind == "return" and last.to_step == instance.current_step
                and workflow_engine.current_step(instance).get("type") == "start")


def _revision(row, value, actor, action):
    if type(value) is not int or value != row.revision:
        raise ValidationError({"revision": "درخواست در این فاصله تغییر کرده است؛ آن را دوباره باز کنید و خلاصه را ببینید."})
    if row.correspondence_settings:
        return
    if EntityEvent.objects.filter(
        entity=row.entity,
        record_id=row.id,
        event_type="correspondence.signed",
        metadata__data_revision=row.revision,
        metadata__actor_id=str(actor.id),
        after__action=action,
    ).exists():
        raise ValidationError("این نسخهٔ درخواست قبلاً امضا شده است؛ برای ارسال دوباره، نسخهٔ تازه‌ای ثبت کنید.")


def _receipt(entity, row, actor, image, action, instance, data_revision, step):
    stamp, document = {}, {}
    if row.correspondence_settings:
        stamp = docs.receipt_values(row, actor, image, step)
        document = docs.archive(row, actor, stamp, instance)
    snapshot = {
        "type": row.correspondence_settings,
        "files": [dict(docs.file_payload(item), sha256=item.attributes.get("sha256")) for item in docs.assets(row)],
        "data": row.data,
        "form_version": str(row.form_version_id) if row.form_version_id else None,
        "revision": data_revision,
    }
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    receipt = emit(
        entity,
        actor,
        "correspondence.signed",
        record_id=row.id,
        after={"action": action, "digest": digest, "snapshot": snapshot, "stamp": stamp, "document": document},
        metadata={
            "data_revision": data_revision,
            "form_version": snapshot["form_version"],
            "workflow_version": str(instance.version_id),
            "workflow_instance": str(instance.id),
            "signature_id": str(image.id) if image else None,
            "step": step["code"],
            "actor_id": str(actor.id),
        },
    )
    if image is None:
        return receipt
    signatures.audit(
        entity.workspace, actor, "signature.used", image,
        after={"record_id": str(row.id), "action": action, "digest": digest},
        request={"entity": entity.code, "record_id": str(row.id), "action": action},
    )
    return receipt


def notify_transition(instance, actor, transition):
    """Create only scoped, preference-aware inbox messages after a route change."""
    record = EntityRecord.objects.filter(entity=instance.entity, id=instance.record_id).first()
    if record is None:
        return
    destination = f"/entities/{instance.entity.code}/{record.id}"
    if instance.status == "running":
        run = workflow_engine.active_run(instance)
        if run is not None:
            targets = ([run.assignee_id] if run.assignee_id else []) + list(run.candidate_ids or [])
            if targets:
                notify_members(
                    instance.workspace_id, targets, actor_id=actor.id,
                    sender="crm:correspondence:action", entity_name="workflow", entity_id=record.id,
                    title="مکاتبهٔ نیازمند اقدام", message="درخواست مکاتبه برای بررسی به شما ارجاع شد.",
                    data={"crm_event": {"kind": "correspondence_action", "path": destination}},
                )
    if transition.get("kind") in {"reject", "return"} or instance.status == "completed":
        notify_members(
            instance.workspace_id, [record.created_by_id], actor_id=actor.id,
            sender="crm:correspondence:result", entity_name="workflow", entity_id=record.id,
            title="نتیجهٔ مکاتبهٔ شما",
            message=("درخواست شما برای اصلاح بازگردانده شد." if transition.get("kind") == "return"
                     else "درخواست شما رد شد." if transition.get("kind") == "reject"
                     else "بررسی درخواست شما به پایان رسید."),
            data={"crm_event": {"kind": "correspondence_result", "path": destination}},
        )


@transaction.atomic
def sign_and_send(workspace, actor, code, record_id, data, request=None):
    entity, row = _record(workspace, actor, code, record_id, request)
    if row.created_by_id != actor.id:
        raise PermissionDenied("فقط درخواست‌دهنده می‌تواند درخواست خود را امضا و ارسال کند.")
    latest = workflow_engine.instance_for(entity, row.id)
    if latest is not None and latest.status == "completed":
        raise ValidationError("این درخواست پایان یافته است و دوباره قابل ارسال نیست.")
    _revision(row, data.get("revision"), actor, "send")
    step = workflow_engine.start_step(row.workflow_version.graph)
    docs.check_files(row, step)
    image = _signing_image(row, actor, row.correspondence_settings.get("requester_signature", True))
    original_revision = row.revision
    active = workflow_engine.instance_for(entity, row.id, active_only=True)
    if active:
        if not can_resubmit(active):
            raise ValidationError("این درخواست برای اصلاح بازنگشته است؛ مسئول مرحله باید آن را امضا و تأیید کند.")
        transition_code = data.get("transition")
        transition = next(
            (item for item in workflow_engine.transitions_from(active.version.graph, active.current_step)
             if item.get("code") == transition_code),
            None,
        )
        if not transition or transition.get("kind") not in {"approve", "advance"}:
            raise ValidationError({"transition": "مسیر ارسال دوباره برای این مرحله معتبر نیست."})
        instance = workflow_actions.transition(
            workspace, actor, active.id,
            {"transition": transition_code, "revision": data.get("workflow_revision")},
            request, via_correspondence=True,
        )
    else:
        pinned = row.workflow_version
        if pinned.definition.entity_id != entity.id:
            raise ValidationError("نسخهٔ گردش‌کار این درخواست با نوع آن هم‌خوانی ندارد.")
        instance = workflow_actions._start(entity, row.id, actor, pinned.definition, version=pinned)
        if workflow_engine.current_step(instance).get("type") == "start":
            choices = [
                item for item in workflow_engine.transitions_from(instance.version.graph, instance.current_step)
                if not item.get("auto") and item.get("kind") in {"approve", "advance"}
            ]
            selected = data.get("transition") or (choices[0]["code"] if len(choices) == 1 else None)
            if selected is None or not any(item["code"] == selected for item in choices):
                raise ValidationError({"transition": "مسیر ارسال درخواست را مشخص کنید."})
            instance = workflow_actions.transition(
                workspace, actor, instance.id,
                {"transition": selected, "revision": instance.revision},
                request, via_correspondence=True,
            )
    _receipt(entity, row, actor, image, "send", instance, original_revision, step)
    return instance


@transaction.atomic
def sign_and_approve(workspace, actor, code, record_id, data, request=None):
    entity, row = _record(workspace, actor, code, record_id, request)
    _revision(row, data.get("revision"), actor, "approve")
    instance = workflow_engine.instance_for(entity, row.id, active_only=True)
    if instance is None:
        raise ValidationError("برای این درخواست مرحلهٔ فعالی وجود ندارد.")
    transition_code = data.get("transition")
    transition = next(
        (item for item in workflow_engine.transitions_from(instance.version.graph, instance.current_step)
         if item.get("code") == transition_code),
        None,
    )
    if not transition or transition.get("kind") not in {"approve", "end", "advance"}:
        raise ValidationError({"transition": "برای امضا و تأیید، مسیر تأیید معتبر را انتخاب کنید."})
    step = workflow_engine.current_step(instance)
    if row.correspondence_settings and (step.get("type") == "start" or not workflow_engine.can_view_instance(actor, instance, request)):
        raise PermissionDenied("مجوز اقدام روی این مرحله از مکاتبه را ندارید.")
    docs.check_files(row, step)
    image = _signing_image(row, actor, step.get("type") == "approval")
    original_revision = row.revision
    instance = workflow_actions.transition(
        workspace, actor, instance.id,
        {"transition": transition_code, "revision": data.get("workflow_revision")},
        request, via_correspondence=True,
    )
    _receipt(entity, row, actor, image, "approve", instance, original_revision, step)
    return instance
