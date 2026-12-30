"""Field rules of a published ticket workflow, shared by execution and simulation."""

from decimal import Decimal

from rest_framework.exceptions import ValidationError

from .entity_rules import NUMBER_KINDS, condition, empty, normalize, validate_condition
from .work_calendar import calendar_zone


ACTION_MODES = {"constant", "actor", "assignee", "creator", "copy", "today", "now", "clear", "add", "subtract"}
SYSTEM_FIELDS = {
    "id", "number", "sequence_id", "workspace_id", "created_by", "created_by_id", "created_at",
    "updated_at", "updated_by_id", "revision", "deleted_at", "recorded_work",
}
TICKET_FIELDS = {
    "workflow_ticket_type": {
        "code": "workflow_ticket_type", "title": "نوع تیکت", "kind": "select",
        "is_active": True, "config": {"provider": "workflow_ticket_types"}, "binding": {"source": "type_id"},
    },
    "workflow_target_minutes": {
        "code": "workflow_target_minutes", "title": "مدت هدف تیکت (دقیقهٔ کاری)", "kind": "integer",
        "is_active": True, "config": {"min": 1, "max": 10 * 365 * 24 * 60},
        "binding": {"source": "target_minutes"},
    },
}


def ticket_values(native):
    return {
        "workflow_ticket_type": str(native.type_id) if native.type_id else None,
        "workflow_target_minutes": native.target_minutes,
    }


def editable(field):
    config = field.get("config", {})
    return (
        field.get("is_active") and field["code"] not in SYSTEM_FIELDS and not field["code"].startswith("__")
        and field.get("binding", {}).get("source") not in SYSTEM_FIELDS
        and not config.get("readonly") and field["kind"] != "computed" and not config.get("auto_number") and not config.get("secret")
        and config.get("provider") != "record_creator"
    )


def validate_rule(rule, fields):
    validate_condition(rule, fields)
    if not rule:
        return
    if rule["op"] in {"and", "or"}:
        for child in rule["rules"]:
            validate_rule(child, fields)
        return
    operand = rule.get("value")
    if isinstance(operand, dict):
        source = operand.get("dynamic")
        if source not in {"today", "actor", "assignee", "field"} or (
            source == "field" and not isinstance(operand.get("field"), str)
        ) or (source == "field" and operand.get("field") not in fields):
            raise ValidationError("مقدار زندهٔ شرط معتبر نیست.")


def validate_step(step, fields):
    validate_rule(step.get("entry_condition"), fields)
    actions = step.get("field_actions", [])
    if not isinstance(actions, list) or len(actions) > 100:
        raise ValidationError("فهرست اقدامات فیلدی معتبر نیست.")
    for action in actions:
        if not isinstance(action, dict) or not isinstance(action.get("field"), str):
            raise ValidationError("فیلد مقصد اقدام مشخص نشده است.")
        field = fields.get(action["field"])
        if not field or not editable(field):
            raise ValidationError(f"فیلد «{action['field']}» قابل مقداردهی نیست.")
        phase, mode = action.get("phase"), action.get("mode")
        if phase not in ("enter", "exit") or not isinstance(mode, str) or mode not in ACTION_MODES:
            raise ValidationError("زمان یا شیوهٔ اجرای اقدام معتبر نیست.")
        if mode in {"constant", "add", "subtract"}:
            if empty(action.get("value")):
                raise ValidationError("مقدار ثابت اقدام را مشخص کنید یا «خالی‌کردن» را انتخاب کنید.")
            normalize(field, action.get("value"))
        if mode in {"add", "subtract"} and (field["kind"] not in NUMBER_KINDS or empty(action.get("value"))):
            raise ValidationError("جمع و تفریق فقط برای فیلد عددی با مقدار ثابت مجاز است.")
        if mode == "copy":
            source = fields.get(action.get("source")) if isinstance(action.get("source"), str) else None
            if not source or not source.get("is_active") or source["config"].get("secret"):
                raise ValidationError("فیلد مبدأ کپی معتبر نیست.")
            if source["kind"] != field["kind"] and not {source["kind"], field["kind"]} <= NUMBER_KINDS:
                raise ValidationError("نوع فیلد مبدأ و مقصد باید سازگار باشد.")
        if mode in {"actor", "creator", "assignee"} and field["kind"] != "user":
            raise ValidationError("برای مقدار کاربر، فیلد مقصد باید از نوع کاربر باشد.")
        if (mode == "today" and field["kind"] != "date") or (
            mode == "now" and field["kind"] not in {"date", "datetime", "time"}
        ):
            raise ValidationError("نوع فیلد مقصد برای مقدار تاریخ یا ساعت مناسب نیست.")
        validate_rule(action.get("condition"), fields)


def live_rule(rule, values, workspace, actor, assignee, now):
    if not rule:
        return rule
    if rule["op"] in {"and", "or"}:
        return {**rule, "rules": [live_rule(child, values, workspace, actor, assignee, now) for child in rule["rules"]]}
    right = rule.get("value")
    if not isinstance(right, dict):
        return rule
    return {**rule, "value": {
        "actor": str(actor.pk) if actor else None,
        "assignee": str(assignee.pk) if assignee else None,
        "field": values.get(right.get("field")),
        "today": now.astimezone(calendar_zone(workspace)).date().isoformat(),
    }.get(right.get("dynamic"))}


def has_live_operand(rule):
    if not isinstance(rule, dict):
        return False
    if rule.get("op") in {"and", "or"}:
        return any(has_live_operand(child) for child in rule.get("rules", []))
    right = rule.get("value")
    return isinstance(right, dict) and right.get("dynamic") in ("today", "field", "actor", "assignee")


def evaluate(rule, values, fields, workspace, actor, assignee, now):
    return condition(live_rule(rule, values, workspace, actor, assignee, now), values, fields)


OPERATORS = {
    "eq": "برابر", "ne": "نابرابر", "in": "یکی از", "empty": "خالی است", "not_empty": "خالی نیست",
    "contains": "شامل", "starts_with": "شروع با", "gt": "بزرگ‌تر / بعد از", "gte": "بزرگ‌تر یا مساوی",
    "lt": "کوچک‌تر / قبل از", "between": "بین", "contains_any": "شامل یکی از", "contains_all": "شامل همهٔ",
}


def entry_problem(step, values, fields, workspace, actor, assignee, now):
    rule = live_rule(step.get("entry_condition"), values, workspace, actor, assignee, now)
    if condition(rule, values, fields):
        return ""

    def describe(node):
        if node["op"] in {"and", "or"}:
            join = " و " if node["op"] == "and" else " یا "
            return "(" + join.join(describe(child) for child in node["rules"]) + ")"
        value = values.get(node["field"])
        field = fields.get(node["field"], {})
        title = field.get("title", node["field"])
        choices = {row["id"]: row["title"] for row in field.get("choices", [])}

        def display(val):
            if isinstance(val, list):
                return "، ".join(display(item) for item in val)
            if empty(val):
                return "خالی"
            return choices.get(str(val), str(val))

        right = node.get("value")
        return (
            f"«{title}» (مقدار فعلی: {display(value)}) "
            f"{OPERATORS.get(node['op'], node['op'])} {'' if right is None else display(right)}"
        ).strip()

    return f"شرط ورود به «{step.get('title', step['code'])}» برقرار نیست: {describe(rule)}"


def action_values(step, phase, values, fields, workspace, actor, assignee, now):
    current = dict(values)
    local = now.astimezone(calendar_zone(workspace))
    for action in step.get("field_actions", []):
        if action["phase"] != phase or not evaluate(action.get("condition"), current, fields, workspace, actor, assignee, now):
            continue
        code = action["field"]
        field = fields.get(code)
        if not field or not editable(field):
            raise ValidationError({"workflow": f"فیلد «{code}» دیگر برای گردش‌کار قابل مقداردهی نیست."})
        mode = action["mode"]
        before = current.get(code)
        if mode in {"add", "subtract"}:
            change = Decimal(str(action["value"]))
            value = Decimal(str(before or 0)) + (change if mode == "add" else -change)
        else:
            value = {
                "constant": action.get("value"), "copy": current.get(action.get("source")), "clear": None,
                "actor": str(actor.pk) if actor else None,
                "creator": current.get("__record_creator") or None,
                "assignee": str(assignee.pk) if assignee else None,
                "today": local.date().isoformat(),
                "now": local.date().isoformat() if field["kind"] == "date" else (
                    local.strftime("%H:%M") if field["kind"] == "time" else local.isoformat()
                ),
            }[mode]
        if mode in {"actor", "assignee", "creator"} and value and field["config"].get("multiple"):
            value = [value]
        after = normalize(field, value)
        if field["config"].get("required") and empty(after):
            raise ValidationError({"workflow": f"تکمیل فیلد «{field['title']}» الزامی است."})
        current[code] = after
        yield code, before, after


def apply(instance, step, phase, actor, assignee, now):
    if not step.get("field_actions"):
        return
    from . import ticket_core as core, workflow_engine as engine
    from .entity_directory import ensure_directory_record
    from .entity_records import all_values, apply_workflow_status, save_native, validate_reference
    from .entity_relations import save_relation_links
    from .entity_uniqueness import check_unique
    from .ticket_batch_context import ticket_write
    from plane.db.models import IssueAssignee

    entity = instance.entity
    row, native = engine.record_parts(entity, instance.record_id)
    fields = engine.runtime_fields(instance)
    values = all_values(entity, row, native)
    if native is not None:
        values.update(ticket_values(native))
    values["__record_creator"] = str((native or row).created_by_id or "")
    metadata = {
        "workflow_instance": str(instance.pk), "workflow_step": step["code"],
        "workflow_step_title": step["title"], "workflow_version": instance.version.number, "phase": phase,
    }
    for code, before, after in action_values(step, phase, values, fields, entity.workspace, actor, assignee, now):
        field = fields[code]
        source = field["binding"].get("source")
        if native is None:
            from .entity_records import emit, json_value

            if source or field["config"].get("readonly") or field["kind"] == "file":
                raise ValidationError({code: "تغییر این فیلد در گردش مکاتبه مجاز نیست."})
            old = {**values}
            values[code] = after
            validate_reference(entity, actor, field, after, values, before, fields=fields)
            check_unique(entity, actor, values, old, {code: field}, False, None)
            if before != after:
                if field["config"].get("relation_id"):
                    save_relation_links(entity, row, actor, values, {code: field})
                row.data = {**row.data, code: json_value(after)}
                row.revision += 1
                row.save(update_fields=["data", "revision", "updated_at"])
            emit(entity, actor, "workflow.field_changed", row.id, code, before, after, metadata)
            continue
        if before == after:
            core.record(
                native, actor, "workflow.field_changed", field=code,
                before=before, after=after, field_title=field["title"], **metadata,
            )
            continue
        status_binding = source in {"work_status", "status", "state_id"}
        if status_binding and native.project_id and after:
            from plane.db.models import State

            state = State.objects.filter(project_id=native.project_id, semantic_code=after).order_by("sequence", "id").first()
            if state:
                after = str(state.pk)
        old = dict(values)
        values[code] = after
        if source != "type_id":
            try:
                validate_reference(entity, actor, field, after, values, before, native=native, fields=fields)
            except (ValueError, TypeError) as exc:
                raise ValidationError({code: "شناسه یا مقدار گردش‌کار معتبر نیست."}) from exc
        check_unique(entity, actor, values, old, {code: field}, False, None)
        with ticket_write("workflow", **metadata):
            if status_binding:
                from plane.db.models import State
                from plane.utils.work_statuses import state_status_code

                state = State.objects.filter(project_id=native.project_id, pk=after).first() if native.project_id else None
                status_code = state_status_code(state) if state else after
                apply_workflow_status(entity, actor, native.pk, status_code, metadata)
                native.refresh_from_db()
            elif engine.recipient_field(entity, field):
                recipients = after if isinstance(after, list) else [after] if after else []
                users = [core._member(entity.workspace, uid) for uid in recipients]
                for user in users:
                    core._check_project_member(native, user)
                assigned = IssueAssignee.objects.filter(issue=native)
                for link in assigned.exclude(assignee_id__in=recipients):
                    link.delete()
                for user in users:
                    IssueAssignee.objects.get_or_create(
                        issue=native, assignee=user, defaults={"workspace": entity.workspace, "project_id": native.project_id}
                    )
                if not native.project_id:
                    core._store(native, assignee_id=users[0].pk if users else None)
                native.refresh_from_db()
                core.advance_ticket_revision(native)
            elif source in {"type_id", "target_minutes"}:
                _apply_ticket_property(entity, native, row, actor, source, after, now)
            elif source:
                native = save_native(entity, actor, {code: after}, {code: field}, native)
            else:
                row = row or ensure_directory_record(entity, native)
                if field["config"].get("relation_id"):
                    save_relation_links(entity, row, actor, values, {code: field})
                core.advance_ticket_revision(native)
                row.data = {**row.data, code: after}
                row.revision = native.revision
                row.save(update_fields=["data", "revision", "updated_at"])
            core.record(
                native, actor, "workflow.field_changed", field=code,
                before=before, after=after, field_title=field["title"], **metadata,
            )


def _apply_ticket_property(entity, native, row, actor, source, after, now):
    from plane.db.models import FormLayout, IssueType
    from . import ticket_core as core
    from .entity_directory import ensure_directory_record
    from .entity_issue_types import sync_native_subtype
    from django.core.exceptions import ValidationError as DjangoValidationError

    before_minutes, _ = core.effective_minutes(native)
    if source == "type_id":
        try:
            ticket_type = IssueType.objects.filter(workspace=entity.workspace, is_active=True, pk=after).first() if after else None
        except (DjangoValidationError, ValueError, TypeError) as exc:
            raise ValidationError({"workflow": "نوع تیکت انتخاب‌شده معتبر نیست."}) from exc
        if after and ticket_type is None:
            raise ValidationError({"workflow": "نوع تیکت انتخاب‌شده فعال نیست یا به این فضای کاری تعلق ندارد."})
        native.type = ticket_type
        row = row or ensure_directory_record(entity, native)
        row.subtype = sync_native_subtype(ticket_type) if ticket_type else None
        form = FormLayout.objects.filter(entity=row.subtype or entity).first()
        row.form_version = form.published if form else None
        row.save(update_fields=["subtype", "form_version", "updated_at"])
        update_field = "type"
    else:
        native.target_minutes = after
        update_field = "target_minutes"
    native.updated_by = actor
    native.save(update_fields=[update_field, "updated_by", "updated_at"])
    after_minutes, origin = core.effective_minutes(native)
    if before_minutes != after_minutes:
        core._retarget(native, before_minutes, after_minutes, origin, now)
