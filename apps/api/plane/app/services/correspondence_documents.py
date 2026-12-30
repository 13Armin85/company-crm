"""Private Word output for versioned requests, using the existing template renderer."""
import hashlib
from pathlib import PurePath
from io import BytesIO

from django.core.files.base import ContentFile
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from plane.db.models import (
    LEAVE_ATTACHMENT, LEAVE_DOCUMENT, EntityEvent, EntityType, FileAsset, LeaveTemplateVersion,
    OrganizationRole, SignatureImage, UserOrganizationRole,
)
from . import leave_documents as documents, leave_templates as templates, signatures, workflow_engine as engine
from .entity_records import emit
from .entity_schema import schema_fields

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
FILES = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png"}
DEFAULTS = {
    "state": "draft", "group": "", "description": "", "requester_signature": True,
    "attachment_required": False, "extensions": list(FILES), "max_mb": 5, "max_count": 5, "version": 1,
}


def approvals(graph):
    return [step for step in graph.get("steps", []) if step.get("type") == "approval"]


def prefix(step):
    import re

    code = step["code"]
    if not code.startswith("x_") and re.fullmatch(r"[a-z0-9_-]+", code):
        return "approval_" + code
    return "approval_x_" + code.encode().hex()


def slot_labels(key, title):
    return {
        f"{key}_{suffix}": f"{label} {title}"
        for suffix, label in (("signature", "امضای"), ("name", "نام"), ("job", "سمت"),
                              ("date", "تاریخ"), ("time", "ساعت"), ("signed_at", "زمان امضای"))
    }


def signer(workspace, actor, now):
    from .work_calendar import calendar_zone
    from .work_calendar_actions import fa_date

    local = now.astimezone(calendar_zone(workspace))
    roles = UserOrganizationRole.objects.filter(workspace=workspace, user=actor, is_active=True, role__is_active=True)
    date, time = fa_date(local.date()), engine.fa_number(local.strftime("%H:%M"))
    return {"name": engine.user_name(actor), "job": "، ".join(roles.values_list("role__name", flat=True)),
            "date": date, "time": time, "signed_at": f"{date} ساعت {time}"}


def fields_for(entity, graph, settings, form=None):
    labels = {"request_number": "شماره پیگیری", "requester": "درخواست‌کننده", "unit": "واحد", "created_at": "تاریخ ثبت"}
    for code, field in schema_fields(entity, version=form)[1].items():
        if field["is_active"] and not field["config"].get("secret"):
            labels["field_" + code] = field["title"]
    if settings.get("requester_signature", True):
        labels.update(slot_labels("requester", "درخواست‌کننده"))
    for step in approvals(graph):
        labels.update(slot_labels(prefix(step), step["title"]))
    return labels


def published(entity):
    definition = engine.definition_for(entity)
    return engine.published_version(definition) if definition else None


def active(entity):
    return LeaveTemplateVersion.objects.filter(correspondence_type=entity, status="active").first()


def missing_slots(graph, template, leave=False):
    if not template:
        return []
    steps = approvals(graph)
    result = []
    for index, step in enumerate(steps):
        keys = {prefix(step) + "_signature"}
        if leave:
            if index == 0:
                keys.add("first_approver_signature")
            if index == len(steps) - 1:
                keys.update({"ceo_signature", "manager_signature"})
        if not keys.intersection(template.placeholders):
            result.append(f"برای مرحلهٔ تأیید {step['title']} متغیر امضا در قالب نیست")
    return result


def confirm(messages, data):
    if messages and str(data.get("confirm_missing", "")).lower() != "true":
        raise ValidationError({"confirm_missing": messages})


def check_publication(entity, graph, data):
    if entity.adapter == "leave_request":
        confirm(missing_slots(graph, templates.active(entity.workspace), True), data)
    elif entity.view_settings.get("internal_correspondence"):
        confirm(missing_slots(graph, active(entity)), data)


def snapshot(entity):
    config = entity.view_settings.get("correspondence")
    if not config:
        return {}
    if config["state"] != "active":
        raise ValidationError("این نوع هنوز آماده نیست.")
    template = active(entity)
    return {**config, "title": entity.title, "template": str(template.id) if template else None}


def template_for(row):
    template_id = row.correspondence_settings.get("template")
    if template_id:
        return LeaveTemplateVersion.objects.filter(correspondence_type=row.entity, pk=template_id).first()
    return active(row.entity)


def problem(row):
    template = template_for(row)
    if template is None:
        return "قالب Word در دسترس نیست. از مدیر بخواهید قالب این نوع را فعال کند."
    problems = templates.warnings(template, templates.local_today(row.workspace))
    if template.status != "active" and not (template.status == "inactive" and template.activated_at and active(row.entity)):
        problems.append("قالب غیرفعال است.")
    if problems:
        return " ".join(problems) + " مدیر باید قالب را به‌روز کند."
    return ""


def assets(row):
    return FileAsset.objects.filter(workspace=row.workspace, entity_type=LEAVE_ATTACHMENT, entity_identifier=str(row.id)).order_by("created_at")


def file_payload(asset):
    return {"id": str(asset.id), "name": asset.attributes["name"], "size": asset.size}


def upload(row, actor, file):
    from PIL import Image, UnidentifiedImageError

    settings = row.correspondence_settings
    if not settings or not file:
        raise ValidationError("فایل پیوست را انتخاب کنید.")
    if assets(row).count() >= settings["max_count"]:
        raise ValidationError(f"حداکثر تعداد پیوست {settings['max_count']} است.")
    limit = settings["max_mb"] * 1024 * 1024
    if not 0 < file.size <= limit:
        raise ValidationError(f"فایل خالی است یا حجم آن بیشتر از {settings['max_mb']} مگابایت است.")
    name = PurePath(file.name).name
    ext = PurePath(name).suffix.lower()[1:]
    if ext not in settings["extensions"]:
        raise ValidationError("پسوند مجاز پیوست: " + "، ".join(settings["extensions"]))
    data = file.read(limit + 1)
    if ext == "pdf":
        valid = data.startswith(b"%PDF-") and b"%%EOF" in data[-1024:]
    else:
        try:
            with Image.open(BytesIO(data)) as image:
                valid = image.format == ("PNG" if ext == "png" else "JPEG")
                image.verify()
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
            valid = False
    if not valid or len(data) != file.size:
        raise ValidationError("محتوای فایل با نوع پیوست هم‌خوانی ندارد یا فایل ناقص است.")
    asset = FileAsset.objects.create(
        workspace=row.workspace, user=actor, entity_type=LEAVE_ATTACHMENT, entity_identifier=str(row.id),
        size=file.size, asset=ContentFile(data, name=name), is_uploaded=True,
        attributes={"name": name, "content_type": FILES[ext], "sha256": hashlib.sha256(data).hexdigest()},
    )
    emit(row.entity, actor, "correspondence.attached", row.id, after=file_payload(asset))
    return asset


def check_files(row, step):
    if (row.correspondence_settings.get("attachment_required") or step.get("attachment_required")) and not assets(row).exists():
        raise ValidationError({"attachment": "پیوست لازم است. فاکتور یا مدرک موردنیاز را بارگذاری کنید."})


def receipt_values(row, actor, image, step):
    slot = prefix(step) if step["type"] == "approval" else "requester" if step["type"] == "start" else "review_" + step["code"]
    return {"step": step["code"], "slot": slot,
            "image": str(image.id) if image else "", "person": signer(row.workspace, actor, timezone.now())}


def filled(row, receipts):
    from .entity_records import all_values
    from .work_calendar_actions import fa_date

    template = template_for(row)
    labels = fields_for(row.entity, row.workflow_version.graph, row.correspondence_settings, row.form_version)
    values = {"request_number": row.number, "requester": engine.user_name(row.created_by),
              "unit": row.data.get("letter_unit") or "", "created_at": engine.fa_moment(row.created_at, row.workspace)}
    data = all_values(row.entity, row)
    fields = schema_fields(row.entity, version=row.form_version)[1]
    for code, field in fields.items():
        key = "field_" + code
        if key not in labels:
            continue
        value = data.get(code)
        if field["kind"] == "date" and value:
            from datetime import date

            value = fa_date(date.fromisoformat(str(value)))
        values[key] = "" if value is None else str(value)
    images = {key: None for key in labels if key.endswith("_signature") and not key.startswith("field_")}
    for receipt in receipts:
        slot = receipt["slot"]
        values.update({slot + "_" + key: value for key, value in receipt["person"].items()})
        if receipt["image"]:
            image = SignatureImage.objects.get(pk=receipt["image"], workspace=row.workspace)
            images[slot + "_signature"] = signatures.image_bytes(image)
    return documents.render(templates.content(template), values, images=images)


def archive(row, actor, stamp, instance):
    row.refresh_from_db()
    previous = EntityEvent.objects.filter(entity=row.entity, record_id=row.id, event_type="correspondence.signed").order_by("created_at")
    stamps = []
    for event in previous:
        saved = event.after.get("stamp")
        if saved:
            if saved["slot"] == "requester":
                stamps.clear()
            stamps.append(saved)
    if stamp["slot"] == "requester":
        stamps.clear()
    stamps.append(stamp)
    template = template_for(row)
    if not template or problem(row):
        return {}
    content = filled(row, stamps)
    digest = hashlib.sha256(content).hexdigest()
    asset = FileAsset.objects.create(
        workspace=row.workspace, user=actor, entity_type=LEAVE_DOCUMENT, entity_identifier=str(row.id),
        asset=ContentFile(content, name=f"{row.number}.docx"), size=len(content), is_uploaded=True,
        attributes={"name": f"{row.number}.docx", "content_type": DOCX, "template": str(template.pk), "sha256": digest},
    )
    return {"id": str(asset.id), "revision": row.revision, "digest": digest, "template": str(template.pk), "number": template.number,
            "final": instance.status == "completed"}


def document(row, identifier=None):
    events = EntityEvent.objects.filter(entity=row.entity, record_id=row.id, event_type="correspondence.signed")
    if identifier:
        events = events.filter(after__document__id=str(identifier))
    last = events.order_by("-created_at").first()
    reference = last.after.get("document") if last else None
    if not reference or not identifier and reference.get("revision") != row.revision:
        return None
    return FileAsset.objects.filter(workspace=row.workspace, entity_type=LEAVE_DOCUMENT,
                                    entity_identifier=str(row.id), pk=reference["id"]).first()


def check_leave_template(template, workspace):
    if templates.warnings(template, templates.local_today(workspace)):
        raise ValidationError("قالب مرخصی منقضی یا غیرفعال است. از مدیر بخواهید قالب را به‌روز کند.")


def leave_output(row, version, actor, image, step, instance, now):
    from plane.db.models import SignatureImage

    ordered = approvals(instance.version.graph)
    previous = EntityEvent.objects.filter(
        workspace=row.workspace, record_id=row.id, metadata__version_id=str(version.id),
        event_type="leave.manager_signed",
    ).order_by("created_at")
    stamps = {item.after["stamp"]["step"]: item.after["stamp"] for item in previous if item.after.get("stamp")}
    stamp = {"person": signer(row.workspace, actor, now), "step": step["code"], "image": str(image.pk)}
    stamps[step["code"]] = stamp
    values = {**version.document_values}
    images = {key: None for key in documents.SIGNATURE_KEYS}
    images[documents.SIGNATURE_KEY] = signatures.image_bytes(version.signature)
    for position, approval in enumerate(ordered):
        slots = [prefix(approval)]
        if position == 0:
            slots.append("first_approver")
        if position == len(ordered) - 1:
            slots.extend(["ceo", "manager"])
        prior = stamps.get(approval["code"])
        picture = None
        if prior:
            source = SignatureImage.objects.get(workspace=row.workspace, pk=prior["image"])
            picture = signatures.image_bytes(source)
        for key in slots:
            images[key + "_signature"] = picture
            if prior:
                values.update({key + "_" + suffix: value for suffix, value in prior["person"].items()})
    return documents.render(templates.content(version.template_version), values, images=images), stamp
