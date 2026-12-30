"""Administration on the shared page, form, workflow and template definitions."""
from copy import deepcopy
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from plane.db.models import (
    EntityType, FormLayout, FormVersion, FieldDefinition, OrganizationRole,
    LeaveTemplateVersion, WorkflowDefinition, WorkflowVersion,
)
from plane.app.serializers.entity import EntityTypeSerializer
from . import correspondence_documents as docs, workflow_actions as actions, workflow_engine as engine
from .entity_records import emit, default_value
from .entity_schema import bindings, field_dict, validate_layout, schema_fields

COMMON = {
    "title": ("عنوان", "short_text", {"required": True}),
    "letter_requester": ("درخواست‌کننده", "short_text", {"default_dynamic": "profile_name", "readonly": True}),
    "letter_unit": ("واحد", "short_text", {"default_dynamic": "profile_unit", "readonly": True}),
    "letter_description": ("شرح درخواست", "long_text", {"required": True}),
    "letter_date": ("تاریخ درخواست", "date", {"default_dynamic": "today", "readonly": True}),
    "letter_due": ("تاریخ موردنیاز", "date", {}),
}
CASH = {
    "cash_amount": ("مبلغ (ریال)", "integer", {"min": 1, "required": True}),
    "cash_expense": ("شرح هزینه", "long_text", {"required": True}),
    "cash_account": ("حساب یا کارت", "short_text", {}),
    "cash_paid": ("تاریخ پرداخت", "date", {}),
}


def validate_common(values, old, fields, user, entity, creating):
    for code, (_, _, config) in COMMON.items():
        if code not in fields:
            continue
        if config.get("readonly"):
            values[code] = default_value(fields[code], user, entity) if creating else old.get(code)
        if config.get("required") and not str(values.get(code) or "").strip():
            raise ValidationError({code: "تکمیل این فیلد مشترک لازم است."})


def lock_common(entity, layout):
    if not entity.view_settings.get("correspondence"):
        return
    selected = {item["field"]: item for item in bindings(layout)}
    for code, (title, _, config) in COMMON.items():
        item = selected.get(code)
        if not item or item.get("hidden") or item.get("source") or item.get("visible_if"):
            raise ValidationError(f"فیلد مشترک «{title}» باید در فرم بماند.")
        item.update({"title": title, "required": bool(config.get("required")), "readonly": bool(config.get("readonly"))})


def settings(entity):
    config = entity.view_settings.get("correspondence")
    return config or {**docs.DEFAULTS, "state": "active" if entity.is_active else "inactive", "version": 0}


def current(entity):
    draft = WorkflowVersion.objects.filter(definition__entity=entity, status="draft").order_by("-number").first()
    return draft or docs.published(entity)


def describe(entity, admin=False):
    config = settings(entity)
    route = current(entity)
    leave = entity.adapter == "leave_request"
    result = {
        "code": entity.code, "title": entity.title, "leave": leave, **config,
        "ready": leave or bool(route and route.status == "published" and config["state"] == "active"),
        "draft": bool(route and route.status == "draft"),
        "workflow_number": route.number if route else None,
    }
    if admin:
        rows = LeaveTemplateVersion.objects.filter(workspace=entity.workspace, correspondence_type=None if leave else entity)
        graph = route.graph if route else {}
        today = docs.templates.local_today(entity.workspace)
        result["templates"] = [
            {**docs.templates.serialize(item, today), "missing": docs.missing_slots(graph, item, leave)}
            for item in rows.select_related("created_by")
        ]
        if leave:
            labels = {key: pair[0] for key, pair in docs.documents.PLACEHOLDERS.items()}
            for step in docs.approvals(graph):
                labels.update(docs.slot_labels(docs.prefix(step), step["title"]))
        else:
            labels = docs.fields_for(entity, graph, config)
        result["labels"] = labels
        result["form_number"] = entity.form_layout.published.number if hasattr(entity, "form_layout") and entity.form_layout.published else None
    return result


def entities(workspace):
    from django.db.models import Q

    return EntityType.objects.filter(workspace=workspace, parent=None).filter(
        Q(adapter="leave_request") | Q(adapter="", view_settings__internal_correspondence=True)
    ).order_by("view_settings__correspondence__order", "title")


def graph_for(cash=False, role=None):
    steps = [
        {"code": "submit", "type": "start", "title": "ثبت", "assignee": {"type": "subject"}},
        {"code": "manager", "type": "approval", "title": "تأیید مدیر مستقیم", "assignee": {"type": "direct_manager"}},
        {"code": "done", "type": "end", "title": "پرداخت و بستن" if cash else "تأیید شد", "assignee": {"type": "none"}},
        {"code": "rejected", "type": "end", "title": "رد شد", "assignee": {"type": "none"}},
    ]

    def edge(code, start, end, kind, label, **extra):
        return {"code": code, "from": start, "to": end, "kind": kind, "label": label, **extra}

    transitions = [edge("send", "submit", "manager", "advance", "ارسال")]
    if cash:
        steps[1].update(ordered_exits=True, attachment_required=True)
        steps[2]["field_actions"] = [{"phase": "enter", "field": "cash_paid", "mode": "today"}]
        steps.insert(2, {"code": "finance", "type": "approval", "title": "تأیید مدیر مالی",
                         "assignee": {"type": "role", "role_id": str(role.id)} if role else {"type": "upper_manager"}})
        transitions.append(edge("high", "manager", "finance", "approve", "ارجاع به مدیر مالی",
                                condition={"field": "cash_amount", "op": "gt", "value": 100000000}))
    for step in steps:
        if step["type"] != "approval":
            continue
        code = step["code"]
        transitions.extend([
            edge(code + "_reject", code, "rejected", "reject", "رد", reason_required=True),
            edge(code + "_return", code, "submit", "return", "بازگشت برای اصلاح", reason_required=True),
            edge(code + "_ok", code, "done", "approve", "تأیید", default=cash and code == "manager"),
        ])
    return {"steps": steps, "transitions": transitions}


def new_type(workspace, actor, data):
    source = data.get("source")
    cash = source == "petty-cash"
    original = get_object_or_404(entities(workspace), code=source, adapter="") if source and not cash else None
    serializer = EntityTypeSerializer(data={"code": data.get("code"), "title": data.get("title")}, context={"workspace": workspace})
    serializer.is_valid(raise_exception=True)
    if EntityType.objects.filter(workspace=workspace, code=serializer.validated_data["code"]).exists():
        raise ValidationError({"code": "این کد قبلاً استفاده شده است."})
    options = deepcopy(settings(original)) if original else {
        **docs.DEFAULTS, "attachment_required": cash,
        "group": "مالی" if cash else "", "description": "فاکتور هزینه را پیوست کنید." if cash else "",
    }
    options.update(state="draft", version=1, order=entities(workspace).count())
    entity = serializer.save(
        workspace=workspace, title_field="title",
        view_settings={"internal_correspondence": True, "navigation_category": "correspondence", "correspondence": options},
    )
    definitions = {**COMMON, **(CASH if cash else {})}
    for code, (title, kind, config) in definitions.items():
        field, _ = FieldDefinition.objects.get_or_create(
            workspace=workspace, code=code, defaults={"kind": kind, "title": title, "config": config}
        )
        if field.kind != kind or not field.is_active:
            raise ValidationError(f"کد «{code}» در کتابخانهٔ فرم برای فیلد ناسازگار استفاده شده است.")
    graph = None
    if original:
        if not hasattr(original, "form_layout") or not original.form_layout.published:
            raise ValidationError("نوع مبدأ فرم منتشرشده ندارد.")
        layout = deepcopy(original.form_layout.published.schema)
        layout.pop("_field_snapshot", None)
        if route := current(original):
            graph = deepcopy(route.graph)
    else:
        layout = {"tabs": [], "sections": [{"id": "main", "title": "اطلاعات درخواست", "columns": 2, "bindings": [
            {"field": code, "title": title, "required": bool(config.get("required")), "readonly": bool(config.get("readonly"))}
            for code, (title, _, config) in definitions.items()
        ]}]}
    lock_common(entity, layout)
    validate_layout(entity, layout)
    form = FormLayout.objects.create(entity=entity, draft=layout)
    codes = {item["field"] for item in bindings(layout)}
    snapshot = {field.code: field_dict(field) for field in FieldDefinition.objects.filter(workspace=workspace, code__in=codes)}
    form.published = FormVersion.objects.create(
        layout=form, number=1, schema={**layout, "_field_snapshot": snapshot}, change_note="ساخت نوع مکاتبه", created_by=actor
    )
    form.save()
    emit(entity, actor, "definition.form_published", after=layout, metadata={"version": 1})
    role = OrganizationRole.objects.filter(workspace=workspace, name__contains="مدیر مالی", is_active=True).first()
    actions.create_definition(workspace, actor, {"entity": entity.code, "title": entity.title,
                                                 "graph": graph or graph_for(cash, role)})
    emit(entity, actor, "correspondence.type_created", after={**options, "title": entity.title, "code": entity.code})
    return entity


def configure(entity, actor, data):
    previous = settings(entity)
    if data.get("version", previous["version"]) != previous["version"]:
        raise ValidationError("نوع تغییر کرده است. آخرین نسخه را باز کنید.")
    values = {**previous, **{key: data[key] for key in docs.DEFAULTS if key in data}, "version": previous["version"] + 1}
    title = str(data.get("title", entity.title)).strip()
    if not title or len(title) > 255 or data.get("code") != entity.code:
        raise ValidationError("عنوان را کامل کنید. کد نوع ثابت است.")
    if values["state"] not in ("active", "inactive", "draft"):
        raise ValidationError("وضعیت معتبر نیست.")
    for key in ("attachment_required", "requester_signature"):
        if type(values[key]) is not bool:
            raise ValidationError("تنظیم پیوست و امضا معتبر نیست.")
    for key, upper in (("max_mb", 25), ("max_count", 20)):
        if type(values[key]) is not int or not 1 <= values[key] <= upper:
            raise ValidationError(f"حد مجاز بین ۱ تا {upper} است.")
    extensions = values["extensions"]
    if not isinstance(extensions, list) or not extensions or any(str(ext) not in docs.FILES for ext in extensions):
        raise ValidationError("نوع فایل مجاز را انتخاب کنید.")
    values["description"] = str(values["description"])[:3000]
    values["group"] = str(values["group"])[:100]
    template = docs.active(entity)
    if values["state"] == "active":
        version = docs.published(entity)
        if version is None:
            raise ValidationError("این نوع هنوز آماده نیست. گردش‌کار را منتشر کنید.")
        messages = docs.missing_slots(version.graph, template)
        if template and values["requester_signature"] and "requester_signature" not in template.placeholders:
            messages.append("متغیر امضای درخواست‌کننده در قالب نیست.")
        docs.confirm(messages, data)
    emit(entity, actor, "correspondence.type_updated", before={**previous, "title": entity.title}, after={**values, "title": title})
    entity.view_settings = {**entity.view_settings, "correspondence": values}
    entity.title = title
    entity.save()


def template_action(entity, actor, data, file):
    route = current(entity)
    graph = route.graph if route else {}
    labels = docs.fields_for(entity, graph, settings(entity))
    action = data.get("action")
    if action == "upload":
        return docs.templates.upload(entity.workspace, actor, file, data, entity=entity, catalog=labels)
    identifier = data.get("template")
    if action == "activate":
        template = docs.templates._get(entity.workspace, identifier, lock=True, entity=entity)
        messages = docs.missing_slots(graph, template)
        if settings(entity)["requester_signature"] and "requester_signature" not in template.placeholders:
            messages.append("متغیر امضای درخواست‌کننده در قالب نیست.")
        docs.confirm(messages, data)
        return docs.templates.activate(entity.workspace, actor, identifier, entity=entity)
    if action == "expire":
        return docs.templates.update(entity.workspace, actor, identifier, {"expires_at": data.get("expires_at")}, entity=entity)
    if action == "deprecate":
        return docs.templates.update(entity.workspace, actor, identifier, {"deprecate": True}, entity=entity)
    raise ValidationError("اقدام قالب معتبر نیست.")
