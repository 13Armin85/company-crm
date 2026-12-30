"""Workflow engine, read side: the only place that evaluates graphs, assignees and deadlines.

Nothing in this module writes to the database. ``workflow_actions`` is the
only writer and calls these functions; views call only these two modules.

Decisions (see docs/TICKET-4-DELIVERY.fa.md):
- the step/transition graph is a validated JSON snapshot on the version;
- deadlines use the working calendar of the step assignee (``work_calendar``);
  a group step without a single assignee uses the company calendar;
- conditions are ``entity_rules`` conditions, statuses are the record's own
  statuses, manager scope is ``access_control.manager_chains``.
"""

from collections import deque
from copy import deepcopy
from uuid import UUID

from django.conf import settings as django_settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, ValidationError

from plane.db.models import (
    EntityRecord,
    EntityType,
    FieldDefinition,
    LookupValue,
    OrganizationRole,
    OrganizationUnitDelegate,
    User,
    UserAbsence,
    UserOrganizationRole,
    WorkflowDecision,
    WorkflowDefinition,
    WorkflowExtension,
    WorkflowInstance,
    WorkflowStepRun,
    WorkflowVersion,
    WorkspaceMember,
)
from .access_control import delegation_context, has_permission, management_relation, manager_chains
from .entity_rules import compute, condition, condition_fields, empty, validate_condition
from .entity_schema import schema_fields, is_ticket_recipient_alias
from .work_calendar import (
    add_available_time,
    add_working_time,
    available_minutes_between,
    calendar_zone,
    working_minutes_between,
)
from .work_calendar_actions import fa_date
from . import workflow_fields

STEP_TYPES = {"start": "شروع", "normal": "عادی", "approval": "تأیید", "end": "پایان"}
TRANSITION_KINDS = {
    "approve": "تأیید",
    "reject": "رد",
    "return": "بازگشت برای اصلاح",
    "refer": "ارجاع",
    "end": "پایان",
    "advance": "ادامه",
}
ASSIGNEE_TYPES = {
    "user": "کاربر مشخص",
    "role": "نقش سازمانی",
    "record_field": "فیلد کاربرِ رکورد",
    "subject": "فرد رکورد",
    "direct_manager": "مدیر مستقیم",
    "upper_manager": "مدیر بالادست",
    "none": "بدون مسئول",
}
FORWARD_KINDS = {"approve", "advance", "end"}
REASON_KINDS = {"reject", "return"}
PAUSE_KINDS = {"customer": "در انتظار پاسخ مشتری", "formal": "توقف رسمی"}
LEAVE_STATUSES = [
    ("pending", "در انتظار تأیید"),
    ("scheduled", "تأییدشده (ثبت غیبت)"),
    ("cancelled", "لغوشده"),
    ("ended", "پایان‌یافته"),
]
# Project tickets keep Plane states; a task-status code maps to the project's state group.
STATE_GROUPS = {
    "todo": "unstarted",
    "in_progress": "started",
    "review": "started",
    "blocked": "started",
    "done": "completed",
}
CONFLICT_MESSAGE = "این درخواست هم‌زمان توسط فرد دیگری تغییر کرده است؛ صفحه را تازه کنید."
FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


class Conflict(APIException):
    status_code = 409
    default_detail = CONFLICT_MESSAGE


def json_safe(value):
    from .entity_records import json_value

    return json_value(value)


def max_auto_steps():
    return int(getattr(django_settings, "WORKFLOW_MAX_AUTO_STEPS", 10))


def fa_number(value):
    return str(value).translate(FA_DIGITS)


def fa_moment(value, workspace):
    if value is None:
        return ""
    local = value.astimezone(calendar_zone(workspace))
    return f"{fa_date(local.date())} ساعت {fa_number(local.strftime('%H:%M'))}"


def iso(value, workspace):
    return value.astimezone(calendar_zone(workspace)).isoformat() if value else None


def user_name(user):
    return (user.display_name or user.email or user.username) if user else ""


def company_calendar_user():
    """A placeholder person with no personal or unit schedule: resolves to the company calendar."""
    return User(id=UUID(int=0))


# ---------------------------------------------------------------- record sources
#
# A record source lets a record that is not an entity-engine adapter (e.g. a leave
# request with its own versions and documents) run on this engine unchanged. A
# source is an object with: ``get(workspace, record_id)``, ``status_options(entity)``,
# ``status(native)``, ``subject(native)``, ``title(native)``, ``values(native)``,
# ``apply_status(entity, actor, record_id, code, metadata)``, ``can_view(actor,
# native, request)``, ``blocks_transition(instance, row)`` (message or None),
# ``can_cancel(actor, instance, native)``, ``on_cancel(instance, actor, reason, now)``
# and ``default_graph(definition)``.

RECORD_SOURCE_MODULES = ("plane.app.services.leave_requests",)
_record_sources = {}


def version_settings(version):
    """Published settings are part of the pinned route, including an empty snapshot."""
    return version.settings_snapshot if isinstance(version.settings_snapshot, dict) else version.definition.settings


def support_matrix(workspace):
    """Show every configured record type and the native operations outside this engine."""
    rows = []
    correspondence_targets = []
    configured = list(
        EntityType.objects.filter(workspace=workspace, is_active=True).select_related("parent").order_by("title")
    )
    for entity in configured:
        root = entity.parent or entity
        if root.adapter in {"user", "unit", "project"}:
            support = "unsupported"
            reason = "این داده، درخواست مرحله‌ای نیست و انتقال وضعیت برای آن تعریف نشده است."
            actions = []
        elif root.adapter == "leave_request":
            support = "dedicated"
            reason = "ارسال و امضا در مسیر مرخصی انجام می‌شود؛ تصمیم‌ها از موتور گردش‌کار استفاده می‌کنند."
            actions = ["ارسال", "تأیید", "رد", "بازگشت", "لغو"]
        elif root.view_settings.get("internal_correspondence") is True:
            support = "dedicated"
            reason = "ارسال و تأیید با امضای ثبت‌شده انجام می‌شود؛ مسیر و وضعیت باید برای این نوع درخواست منتشر شوند."
            actions = ["امضا و ارسال", "امضا و تأیید", "رد", "بازگشت", "لغو"]
            correspondence_targets.append({"code": entity.code, "title": entity.title})
        elif root.adapter == "ticket":
            support = "dedicated"
            reason = "ایجاد و تماس در همان تیکت انجام می‌شود؛ مرحله‌ها در طراح گردش‌کار تنظیم می‌شوند."
            actions = ["شروع", "ارجاع", "تأیید", "رد", "بازگشت", "بستن"]
        else:
            support = "general"
            reason = "برای انتشار، فیلد وضعیت و مسیر معتبر باید تعریف شود."
            actions = ["شروع", "تأیید", "رد", "بازگشت", "ارجاع", "لغو"]
        rows.append(
            {
                "code": entity.code,
                "title": f"{root.title} / {entity.title}" if entity.parent_id else entity.title,
                "support": support,
                "start_event": (
                    "امضا و ارسال"
                    if root.view_settings.get("internal_correspondence") is True
                    else "ثبت و امضا"
                    if root.adapter == "leave_request"
                    else "ثبت رکورد"
                    if support != "unsupported"
                    else "—"
                ),
                "actions": actions,
                "reason": reason,
                "design_targets": [{"code": entity.code, "title": entity.title}] if support != "unsupported" else [],
            }
        )
    rows.extend(
        [
            {
                "code": "portal_request",
                "title": "درخواست درگاه مشتری",
                "support": "dedicated",
                "start_event": "ثبت درخواست مشتری",
                "actions": ["ثبت", "پاسخ", "تغییر وضعیت", "بستن"],
                "reason": "درخواست روی تیکت ذخیره می‌شود؛ وضعیت قابل نمایش برای مشتری جداگانه کنترل می‌شود.",
            },
            {
                "code": "calendar_event",
                "title": "رویداد تقویم",
                "support": "unsupported",
                "start_event": "—",
                "actions": [],
                "reason": "رویداد، برنامهٔ زمانی است و هنوز مسیر تأیید مرحله‌ای ندارد.",
            },
            {
                "code": "support_activity",
                "title": "فعالیت پشتیبانی",
                "support": "unsupported",
                "start_event": "—",
                "actions": [],
                "reason": "ثبت بازهٔ زمانی و تأیید آن در جریان فعالیت انجام می‌شود.",
            },
            {
                "code": "daily_report",
                "title": "گزارش روزانه",
                "support": "unsupported",
                "start_event": "—",
                "actions": [],
                "reason": "گزارش روزانه گردش‌کار مرحله‌ای قابل تنظیم ندارد.",
            },
            {
                "code": "internal_correspondence",
                "design_targets": correspondence_targets,
                "title": "مکاتبات داخلی",
                "support": "dedicated",
                "start_event": "امضا و ارسال درخواست",
                "actions": ["امضا و ارسال", "امضا و تأیید", "رد", "بازگشت", "لغو"],
                "reason": "برای هر نوع مکاتبه باید فرم و مسیر تأیید جداگانه منتشر شود و تصویر امضای مجاز ثبت شده باشد.",
            },
        ]
    )
    # Native settings, report tables and account forms also belong in the matrix:
    # each visible surface explicitly says whether it has a workflow adapter.
    from .surface_config import SURFACES

    entities_by_code = {row["code"]: row for row in rows}
    source_targets_by_adapter = {}
    for entity in configured:
        if not entity.parent_id and record_source(entity) is not None:
            source_targets_by_adapter.setdefault(entity.adapter, []).append(entities_by_code[entity.code])
    for code, spec in sorted(SURFACES.items()):
        target = entities_by_code.get(spec.get("engine"))
        if spec.get("workflow_adapter"):
            source_targets = source_targets_by_adapter.get(spec["workflow_adapter"], [])
            target = source_targets[0] if source_targets else None
        if spec.get("workflow_adapter") and target and target["support"] == "dedicated":
            target = {
                **target,
                "design_targets": [
                    destination for row in source_targets for destination in row.get("design_targets", [])
                ],
            }
        rows.append(
            {
                "code": f"surface:{code}",
                "title": spec["title"],
                "support": target["support"] if target else "unsupported",
                "start_event": target["start_event"] if target else "—",
                "actions": target["actions"] if target else [],
                "reason": (
                    f"از مسیر مشترک «{target['title']}» استفاده می‌کند. {target['reason']}"
                    if target
                    else "این فرم یا جدول مسیر تأیید مستقل ندارد؛ ثبت و مجوزها در سرویس اختصاصی همان بخش کنترل می‌شوند."
                ),
                "design_targets": target.get("design_targets", []) if target else [],
            }
        )
    return rows


def register_record_source(adapter, source):
    _record_sources[adapter] = source


def record_source(entity):
    if not _record_sources:
        from importlib import import_module

        for name in RECORD_SOURCE_MODULES:
            import_module(name)
    return _record_sources.get(getattr(entity, "adapter", "") or "")


# ---------------------------------------------------------------- graph


def steps_of(graph):
    return {step["code"]: step for step in graph.get("steps", []) if isinstance(step, dict) and step.get("code")}


def transitions_from(graph, step_code):
    rows = [row for row in graph.get("transitions", []) if row.get("from") == step_code]
    return [row for row in rows if not row.get("default")] + [row for row in rows if row.get("default")]


def start_step(graph):
    return next((step for step in graph.get("steps", []) if step.get("type") == "start"), None)


def runtime_fields(instance):
    entity = instance.entity
    if not entity.adapter and entity.view_settings.get("internal_correspondence"):
        row = EntityRecord.objects.select_related("form_version").get(entity=entity, id=instance.record_id)
        return entity_fields(entity, row.subtype, version=row.form_version)
    return entity_fields(entity, instance.definition.subtype)


def entity_fields(entity, subtype=None, *, version=None):
    fields = schema_fields(entity, subtype, version=version)[1]
    if entity.adapter in {"ticket", "task"}:
        fields.update(deepcopy(workflow_fields.TICKET_FIELDS))
    source = record_source(entity)
    if source is not None and hasattr(source, "fields"):
        fields.update(source.fields(entity))
    fields["__record_creator"] = {
        "code": "__record_creator",
        "title": "سازندهٔ تیکت / فرستنده",
        "kind": "user",
        "config": {},
        "binding": {},
        "is_active": True,
    }
    if entity.adapter in {"leave_request", "leave"}:
        fields["__requester_roles"] = {
            "code": "__requester_roles",
            "title": "نقش‌های سازمانی متقاضی مرخصی",
            "kind": "role",
            "config": {"multiple": True, "readonly": True, "provider": "workflow_requester_roles"},
            "binding": {},
            "is_active": True,
        }
    return fields


def requester_role_values(entity, values, subject):
    """Role membership is trusted context, never a submitted form value."""
    if entity.adapter not in {"leave_request", "leave"}:
        return values
    roles = []
    if subject is not None and subject.is_active and not subject.is_bot:
        roles = list(
            UserOrganizationRole.objects.filter(
                workspace=entity.workspace,
                user=subject,
                is_active=True,
                deleted_at__isnull=True,
                role__workspace=entity.workspace,
                role__is_active=True,
                role__deleted_at__isnull=True,
                user__member_workspace__workspace=entity.workspace,
                user__member_workspace__is_active=True,
                user__member_workspace__deleted_at__isnull=True,
            )
            .order_by("role_id")
            .values_list("role_id", flat=True)
            .distinct()
        )
    context = {**values, "__requester_roles": [str(role) for role in roles]}
    if entity.adapter == "leave_request":
        context["requester"] = str(subject.pk) if subject else None
    return context


def validate_requester_role_condition(rule, workspace):
    """Role selectors must reference active roles in this company's organization."""
    if rule.get("op") in {"and", "or"}:
        for child in rule.get("rules", []):
            validate_requester_role_condition(child, workspace)
    elif rule.get("field") == "__requester_roles":
        op = rule.get("op")
        if op in {"empty", "not_empty"}:
            return
        if op not in {"contains", "not_contains"}:
            raise ValidationError("عملگر شرط نقش متقاضی معتبر نیست.")
        try:
            role_id = UUID(str(rule.get("value")))
        except (ValueError, TypeError, AttributeError):
            raise ValidationError("نقش سازمانی معتبری را انتخاب کنید.")
        if not OrganizationRole.objects.filter(
            workspace=workspace, pk=role_id, is_active=True, deleted_at__isnull=True
        ).exists():
            raise ValidationError("نقش سازمانی فعال این شرکت را انتخاب کنید.")


def status_fields(entity, subtype=None, fields=None):
    if entity.adapter:
        return []
    fields = fields if fields is not None else entity_fields(entity, subtype)
    return [
        field
        for field in fields.values()
        if field.get("is_active") and field["kind"] == "select" and field.get("lookup")
    ]


def recipient_field(entity, field):
    return bool(
        entity.adapter in {"ticket", "task"}
        and field
        and field["kind"] == "user"
        and (
            field.get("binding", {}).get("source") in {"assignee_id", "assignee_ids"}
            or is_ticket_recipient_alias(entity, field)
        )
    )


def form_requires(field, values, fields):
    config = field["config"]
    if config.get("hidden") or field.get("hidden_from_form") or not condition(config.get("visible_if"), values, fields):
        return False
    return bool(
        config.get("required") or config.get("required_if") and condition(config["required_if"], values, fields)
    )


def form_graph(definition, graph):
    """Resolve old bindings against the published form, without adding form inputs.

    Removed library fields cannot become invisible requirements. A removed user
    input also cannot keep supplying an implicit assignee; that step is unassigned
    until the designer selects another rule. Unknown field codes remain errors.
    Published version snapshots are never changed here.
    """
    result = deepcopy(graph)
    if not isinstance(result, dict) or not isinstance(result.get("steps"), list):
        return result
    referenced = set()
    for step in result["steps"]:
        if not isinstance(step, dict):
            continue
        if definition.entity.adapter in {"leave_request", "leave"} and step.get("type") in ("start", "end"):
            # Boundary steps have fixed semantics, including drafts saved by older designers.
            step["assignee"] = {"type": "subject" if step["type"] == "start" else "none"}
            step["target_minutes"] = None
        for key in ("required_fields", "editable_fields"):
            if isinstance(step.get(key), list):
                referenced.update(code for code in step[key] if isinstance(code, str))
        rule = step.get("assignee")
        if isinstance(rule, dict) and rule.get("type") == "record_field" and isinstance(rule.get("field"), str):
            referenced.add(rule["field"])
    for transition in result.get("transitions", []) if isinstance(result.get("transitions"), list) else []:
        if isinstance(transition, dict):
            referenced.update(_safe_fields(transition.get("condition")))
    if not referenced:
        return result
    fields = entity_fields(definition.entity, definition.subtype)
    library = set(
        FieldDefinition.all_objects.filter(workspace=definition.workspace, code__in=referenced).values_list(
            "code", flat=True
        )
    )
    recipients = [
        code for code, field in fields.items() if field.get("is_active") and recipient_field(definition.entity, field)
    ]

    def current(code):
        if code in fields and fields[code].get("is_active"):
            return code
        # Compatibility for existing work forms, never a required/default receiver.
        if (
            definition.entity.adapter in {"ticket", "task"}
            and code in {"assignee", "ticket_assignees"}
            and len(recipients) == 1
        ):
            return recipients[0]
        return None if code in library else code

    for step in result["steps"]:
        if not isinstance(step, dict):
            continue
        for key in ("required_fields", "editable_fields"):
            if isinstance(step.get(key), list):
                normalized = []
                for code in step[key]:
                    value = current(code) if isinstance(code, str) else code
                    if (
                        key == "required_fields"
                        and isinstance(value, str)
                        and value in recipients
                        and not (fields[value]["config"].get("required") or fields[value]["config"].get("required_if"))
                    ):
                        continue
                    if value is not None and value not in normalized:
                        normalized.append(value)
                step[key] = normalized
        rule = step.get("assignee")
        if isinstance(rule, dict) and rule.get("type") == "record_field" and isinstance(rule.get("field"), str):
            code = current(rule["field"])
            step["assignee"] = {**rule, "field": code} if code else {"type": "none"}

    def normalize_condition(rule, depth=0):
        if not isinstance(rule, dict) or depth > 8:
            return
        if rule.get("op") in {"and", "or"} and isinstance(rule.get("rules"), list):
            for child in rule["rules"]:
                normalize_condition(child, depth + 1)
        elif isinstance(rule.get("field"), str):
            mapped = current(rule["field"])
            if mapped is not None:
                rule["field"] = mapped

    for transition in result.get("transitions", []) if isinstance(result.get("transitions"), list) else []:
        if isinstance(transition, dict):
            normalize_condition(transition.get("condition"))
    return result


def status_field(entity, definition_settings=None):
    """Code of the form field that carries the record status (for history labels and locks)."""
    fields = entity_fields(entity)
    if entity.adapter in {"ticket", "task"}:
        return next(
            (code for code, f in fields.items() if f["binding"].get("source") in {"work_status", "state_id", "status"}),
            "",
        )
    if not entity.adapter:
        return (definition_settings or {}).get("status_field") or ""
    return ""


def status_options(entity, definition_settings=None, subtype=None):
    """Active statuses of this record type; workflows never define their own statuses."""
    source = record_source(entity)
    if source is not None:
        return source.status_options(entity)
    if entity.adapter == "leave":
        return [{"code": code, "title": title} for code, title in LEAVE_STATUSES]
    if entity.adapter in {"ticket", "task"}:
        return [
            {"code": row.code, "title": row.title}
            for row in LookupValue.objects.filter(
                category__workspace=entity.workspace,
                category__code="task-status",
                category__is_active=True,
                is_active=True,
            ).order_by("position", "id")
        ]
    if not entity.adapter:
        code = (definition_settings or {}).get("status_field")
        field = entity_fields(entity, subtype).get(code) if code else None
        if field and field.get("lookup"):
            rows = LookupValue.objects.filter(
                category__workspace=entity.workspace, category__code=field["lookup"], is_active=True
            ).order_by("position", "id")
            key = (lambda row: row.code) if field["config"].get("lookup_codes") else (lambda row: str(row.id))
            return [{"code": key(row), "title": row.title} for row in rows]
    return []


def _issue(issues, message, step=None, transition=None):
    issues.append({"step": step, "transition": transition, "message": message})


def leave_assignee_problem(step):
    rule = step.get("assignee") or {}
    allowed = (
        {"subject"} if step.get("type") == "start" else {"none"} if step.get("type") == "end" else {"role", "user"}
    )
    if not isinstance(rule, dict):
        return "مسئول مرحلهٔ مرخصی را از کاربر مشخص یا نقش سازمانی انتخاب کنید."
    kind = rule.get("type")
    if (
        not isinstance(kind, str)
        or kind not in allowed
        or "field" in rule
        or (kind != "user" and "user_id" in rule)
        or (kind != "role" and "role_id" in rule)
    ):
        return "مسئول مراحل مرخصی باید کاربر مشخص یا نقش سازمانی باشد؛ شروع با متقاضی و پایان بدون مسئول است."
    return None


def validate_leave_assignees(definition, graph):
    if definition.entity.adapter in {"leave_request", "leave"}:
        for step in graph.get("steps", []):
            message = leave_assignee_problem(step)
            if message:
                raise ValidationError({"graph": message})
        if message := leave_transition_problem(definition, graph):
            raise ValidationError({"graph": message})
    return graph


def leave_transition_problem(definition, graph):
    if definition.entity.adapter not in {"leave_request", "leave"}:
        return None
    for edge in graph.get("transitions", []):
        if not isinstance(edge, dict):
            continue
        if edge.get("kind") == "refer":
            return "ارجاع مرخصی باید به مرحله‌ای با مسئول مشخص (کاربر یا نقش سازمانی) برود؛ از دکمهٔ ادامه استفاده کنید."
    return None


def leave_role_draft(definition, graph):
    graph = deepcopy(graph)
    if definition.entity.adapter in {"leave_request", "leave"}:
        for step in graph.get("steps", []):
            if leave_assignee_problem(step):
                kind = "subject" if step.get("type") == "start" else "none" if step.get("type") == "end" else "role"
                step["assignee"] = {"type": kind}
    return graph


def supports_field_actions(entity):
    return entity.adapter in {"ticket", "task"} or entity.view_settings.get("internal_correspondence") is True


def requires_signature(step, transition):
    return step.get("type") == "approval" and transition.get("kind") in FORWARD_KINDS


def validate_graph(definition, graph):
    """Pre-publish report. Each issue names the step or transition it belongs to."""
    issues = []
    graph = form_graph(definition, graph)
    if not isinstance(graph, dict) or not isinstance(graph.get("steps"), list):
        _issue(issues, "ساختار گردش‌کار معتبر نیست؛ فهرست مرحله‌ها پیدا نشد.")
        return issues
    transitions = graph.get("transitions")
    if not isinstance(transitions, list):
        _issue(issues, "ساختار گردش‌کار معتبر نیست؛ فهرست انتقال‌ها پیدا نشد.")
        return issues
    entity, subtype = definition.entity, definition.subtype
    if message := leave_transition_problem(definition, graph):
        _issue(issues, message)
    fields = entity_fields(entity, subtype)
    condition_codes = set().union(*(_safe_fields(row.get("condition")) for row in transitions if isinstance(row, dict)))
    removed_conditions = {
        code: {"code": code}
        for code in FieldDefinition.all_objects.filter(
            workspace=definition.workspace,
            code__in=condition_codes - set(fields),
        ).values_list("code", flat=True)
    }
    statuses = {row["code"] for row in status_options(entity, definition.settings, subtype)}
    steps, codes, duplicate_codes = {}, [], set()
    for step in graph["steps"]:
        if not isinstance(step, dict):
            _issue(issues, "هر مرحله باید یک شیء باشد.")
            continue
        code = step.get("code")
        if not code or not isinstance(code, str):
            _issue(issues, "هر مرحله باید کد داشته باشد.")
            continue
        if code in steps and code not in duplicate_codes:
            _issue(issues, f"کد مرحلهٔ «{code}» تکراری است.")
            duplicate_codes.add(code)
        steps[code] = step
        codes.append(code)
    starts = [code for code, step in steps.items() if step.get("type") == "start"]
    ends = {code for code, step in steps.items() if step.get("type") == "end"}
    if len(starts) != 1:
        _issue(issues, "گردش‌کار باید دقیقاً یک مرحلهٔ شروع داشته باشد.")
    if not ends:
        _issue(issues, "گردش‌کار دست‌کم یک مرحلهٔ پایان لازم دارد.")
    for code, step in steps.items():
        title = step.get("title") or code
        if not isinstance(step.get("type"), str) or step["type"] not in STEP_TYPES:
            _issue(issues, f"نوع مرحلهٔ «{title}» معتبر نیست.", step=code)
        if not isinstance(step.get("title"), str) or not step["title"].strip():
            _issue(issues, f"مرحلهٔ «{code}» عنوان معتبر ندارد.", step=code)
        if step.get("status_code") and (
            not isinstance(step["status_code"], str) or step["status_code"] not in statuses
        ):
            _issue(issues, f"وضعیت «{step['status_code']}» در فهرست وضعیت‌های فعال این رکورد نیست.", step=code)
        if not step.get("status_code") and statuses:
            _issue(issues, f"برای مرحلهٔ «{title}» وضعیت رکورد انتخاب نشده است.", step=code)
        minutes = step.get("target_minutes")
        if minutes is not None and (not isinstance(minutes, int) or isinstance(minutes, bool) or minutes <= 0):
            _issue(issues, f"مدت هدف مرحلهٔ «{title}» باید عددی مثبت (دقیقهٔ کاری) باشد.", step=code)
        for key, label in (("required_fields", "لازم"), ("editable_fields", "قابل ویرایش")):
            selected = step.get(key) or []
            if not isinstance(selected, list):
                _issue(issues, f"فهرست فیلدهای {label} مرحلهٔ «{title}» معتبر نیست.", step=code)
                continue
            for field in selected:
                if not isinstance(field, str) or field not in fields:
                    _issue(
                        issues,
                        f"در مرحلهٔ «{title}»، ورودی {label} «{field}» شناخته‌شده نیست. "
                        "آن را از فهرست فیلدهای مرحله بردارید و ورودی موردنظر را از فرم منتشرشدهٔ همین نوع کار دوباره انتخاب کنید.",
                        step=code,
                    )
        reminder = step.get("reminder") or {}
        if not isinstance(reminder, dict):
            _issue(issues, f"آستانهٔ یادآوری مرحلهٔ «{title}» معتبر نیست.", step=code)
            reminder = {}
        if reminder:
            value = reminder.get("value")
            if (
                not isinstance(reminder.get("type"), str)
                or reminder["type"] not in {"percent", "minutes"}
                or type(value) is not int
                or value <= 0
            ):
                _issue(issues, f"آستانهٔ یادآوری مرحلهٔ «{title}» معتبر نیست.", step=code)
            elif reminder["type"] == "percent" and value >= 100:
                _issue(issues, f"درصد یادآوری مرحلهٔ «{title}» باید کمتر از ۱۰۰ باشد.", step=code)
        pause = step.get("pause") or {}
        if not isinstance(pause, dict) or any(
            kind not in PAUSE_KINDS or not isinstance(allowed, bool) for kind, allowed in pause.items()
        ):
            _issue(issues, f"تنظیم توقف مرحلهٔ «{title}» معتبر نیست.", step=code)
        if step.get("type") != "end":
            assignee = step.get("assignee") or {}
            message = (
                assignee_rule_problem(definition, assignee, fields)
                if isinstance(assignee, dict)
                else "قاعدهٔ مسئول مرحله معتبر نیست."
            )
            if message:
                _issue(issues, message, step=code)
        if definition.entity.adapter in {"leave_request", "leave"}:
            if message := leave_assignee_problem(step):
                _issue(issues, message, step=code)
        if "attachment_required" in step and (not entity.view_settings.get("internal_correspondence") or type(step["attachment_required"]) is not bool):
            _issue(issues, "شرط پیوست برای مرحله معتبر نیست.", step=code)
        if step.get("field_actions") or step.get("entry_condition") or step.get("ordered_exits"):
            if not supports_field_actions(entity):
                _issue(issues, "اقدامات و شروط فیلدی فقط برای تیکت‌ها مجاز است.", step=code)
            else:
                try:
                    workflow_fields.validate_step(step, fields)
                except (ValidationError, TypeError, KeyError) as exc:
                    _issue(issues, str(getattr(exc, "detail", "تنظیمات فیلدی مرحله معتبر نیست.")), step=code)
    seen = set()
    outgoing = {code: [] for code in steps}
    for index, row in enumerate(transitions):
        if not isinstance(row, dict):
            _issue(issues, f"انتقال شمارهٔ {fa_number(index + 1)} باید یک شیء باشد.")
            continue
        code = row.get("code")
        if not isinstance(code, str) or not code:
            _issue(issues, f"کد انتقال شمارهٔ {fa_number(index + 1)} معتبر نیست.")
            continue
        if row.get("label") is not None and (not isinstance(row["label"], str) or not row["label"].strip()):
            _issue(issues, f"عنوان انتقال «{code}» معتبر نیست.", transition=code)
        label = row.get("label") if isinstance(row.get("label"), str) and row["label"].strip() else code
        if code in seen:
            _issue(issues, f"کد انتقال «{code}» تکراری است.", transition=code)
        seen.add(code)
        if (
            not isinstance(row.get("from"), str)
            or not isinstance(row.get("to"), str)
            or row["from"] not in steps
            or row["to"] not in steps
        ):
            _issue(issues, f"مبدأ یا مقصد انتقال «{label}» مرحلهٔ موجودی نیست.", transition=code)
            continue
        if steps[row["from"]].get("type") == "end":
            _issue(issues, f"از مرحلهٔ پایان نمی‌توان انتقالی داشت («{label}»).", transition=code)
        if not isinstance(row.get("kind"), str) or row["kind"] not in TRANSITION_KINDS:
            _issue(issues, f"نوع انتقال «{label}» معتبر نیست.", transition=code)
            continue
        if row["kind"] in REASON_KINDS and row.get("reason_required") is False:
            _issue(
                issues, f"انتقال «{label}» از نوع رد یا بازگشت است و دلیل آن نمی‌تواند اختیاری باشد.", transition=code
            )
        if row.get("kind") == "refer" and entity.view_settings.get("internal_correspondence"):
            _issue(issues, "برای تغییر مسئول تأیید از تغییر مسئول همین مرحله استفاده کنید.", transition=code)
        if row.get("auto") and (entity.view_settings.get("internal_correspondence") or entity.adapter == "leave_request"):
            if requires_signature(steps[row["from"]], row) or (
                steps[row["from"]].get("type") == "start" and entity.view_settings.get("internal_correspondence")
            ):
                _issue(issues, "ارسال و اقدام مکاتبه باید با تصمیم مسئول مرحله انجام شود.", transition=code)
        if row.get("auto") and row["kind"] in REASON_KINDS:
            _issue(issues, f"انتقال «{label}» دلیل لازم دارد و نمی‌تواند خودکار باشد.", transition=code)
        if row.get("condition") is not None:
            try:
                validate_condition(row["condition"], {**removed_conditions, **fields})
                if supports_field_actions(entity):
                    workflow_fields.validate_rule(row["condition"], {**removed_conditions, **fields})
                validate_requester_role_condition(row["condition"], definition.workspace)
            except (ValidationError, TypeError, KeyError, AttributeError):
                missing = sorted(field for field in _safe_fields(row["condition"]) if field not in fields)
                detail = f" (فیلد ناموجود: {'، '.join(missing)})" if missing else ""
                _issue(issues, f"شرط انتقال «{label}» ناقص یا نامعتبر است{detail}.", transition=code)
        outgoing[row["from"]].append(row)
    for code, step in steps.items():
        defaults = [row for row in outgoing.get(code, []) if row.get("default")]
        if len(defaults) > 1 or any(row.get("condition") for row in defaults):
            _issue(issues, "هر مرحله حداکثر یک خروجی پیش‌فرض بدون شرط دارد.", step=code)
        if step.get("type") != "end" and not outgoing.get(code):
            _issue(
                issues, f"مرحلهٔ «{step.get('title') or code}» انتقال خروجی ندارد و فرایند در آن گیر می‌کند.", step=code
            )
    if len(starts) == 1:
        reachable = _reach(starts[0], outgoing)
        for code in codes:
            if code not in reachable:
                _issue(issues, f"مرحلهٔ «{steps[code].get('title') or code}» از مرحلهٔ شروع قابل دسترسی نیست.", step=code)
    # Every step must still be able to finish; a return loop is fine while an exit exists.
    for code in codes:
        if code in ends:
            continue
        if not (_reach(code, outgoing) & ends):
            _issue(issues, f"از مرحلهٔ «{steps[code].get('title') or code}» هیچ راهی به پایان وجود ندارد.", step=code)
    auto = {code: [row for row in rows if row.get("auto")] for code, rows in outgoing.items()}
    cycle = _auto_cycle(auto)
    if cycle:
        names = " ← ".join(str(steps[code].get("title") or code) for code in cycle)
        _issue(issues, f"چرخهٔ انتقال‌های خودکار بدون اقدام انسانی وجود دارد: {names}.", step=cycle[0])
    return issues


def _safe_fields(rule):
    try:
        return condition_fields(rule)
    except (AttributeError, KeyError, TypeError, RecursionError):
        return set()


def _reach(start, outgoing):
    seen, queue = {start}, deque([start])
    while queue:
        for row in outgoing.get(queue.popleft(), []):
            if row.get("to") not in seen:
                seen.add(row["to"])
                queue.append(row["to"])
    return seen


def _auto_cycle(auto):
    state, path = {}, []

    def visit(code):
        state[code] = 1
        path.append(code)
        for row in auto.get(code, []):
            target = row.get("to")
            if state.get(target) == 1:
                return path[path.index(target) :] + [target]
            if state.get(target) is None:
                found = visit(target)
                if found:
                    return found
        state[code] = 2
        path.pop()
        return None

    for code in auto:
        if state.get(code) is None:
            found = visit(code)
            if found:
                return found
    return None


def assignee_rule_problem(definition, rule, fields):
    kind = rule.get("type") or "none"
    if not isinstance(kind, str) or kind not in ASSIGNEE_TYPES:
        return "قاعدهٔ مسئول مرحله معتبر نیست."
    workspace = definition.workspace
    if kind == "user":
        try:
            active = bool(rule.get("user_id")) and _members(workspace).filter(member_id=rule["user_id"]).exists()
        except (ValueError, TypeError, DjangoValidationError):
            active = False
        if not active:
            return "کاربر مسئول انتخاب‌شده عضو فعال این شرکت نیست."
    if kind == "role":
        try:
            active = (
                bool(rule.get("role_id"))
                and OrganizationRole.objects.filter(workspace=workspace, id=rule["role_id"], is_active=True).exists()
            )
        except (ValueError, TypeError, DjangoValidationError):
            active = False
        if not active:
            return "نقش مسئول انتخاب‌شده فعال نیست یا وجود ندارد."
    if kind == "record_field":
        field_code = rule.get("field")
        field = fields.get(field_code) if isinstance(field_code, str) else None
        if not field or field["kind"] != "user":
            return "ورودی انتخاب‌شده برای مسئول مرحله در فرم منتشرشده وجود ندارد یا از نوع کاربر نیست؛ از فهرست ورودی‌های کاربر همین فرم انتخاب کنید یا قاعدهٔ دیگری برای مسئول مرحله تعیین کنید."
    return None


def _members(workspace):
    return WorkspaceMember.objects.filter(workspace=workspace, is_active=True, member__is_active=True)


# ---------------------------------------------------------------- record context


def record_parts(entity, record_id):
    """(sidecar row, native row) of a record by its public id; no access checks."""
    from .entity_records import ADAPTERS

    source = record_source(entity)
    if source is not None:
        return None, source.get(entity.workspace, record_id)
    if entity.adapter:
        from .entity_records import base_native_rows

        native = base_native_rows(entity).filter(id=record_id).first()
        row = EntityRecord.objects.filter(entity=entity, source_id=record_id).first()
        return row, native
    return EntityRecord.objects.filter(entity=entity, id=record_id).first(), None


def record_values(entity, row, native):
    from .entity_records import all_values

    source = record_source(entity)
    if source is not None:
        values = source.values(native) if native is not None else {}
        values["__record_creator"] = str(getattr(native, "created_by_id", "") or "")
        if entity.adapter in {"leave_request", "leave"}:
            values = requester_role_values(entity, values, source.subject(native) if native else None)
        return values
    values = all_values(entity, row, native)
    if entity.adapter in {"ticket", "task"} and native is not None:
        values.update(workflow_fields.ticket_values(native))
    # Form controls use project state UUIDs; workflow status options use the
    # shared status catalog. Conditions must compare the same representation.
    if entity.adapter in {"ticket", "task"} and getattr(native, "project_id", None) and native.state_id:
        from plane.utils.work_statuses import state_status_code

        for code, field in entity_fields(entity, row.subtype if row else None).items():
            if field.get("binding", {}).get("source") in {"work_status", "state_id"}:
                values[code] = state_status_code(native.state) or str(native.state_id)
    values["__record_creator"] = str(getattr(native or row, "created_by_id", "") or "")
    if entity.adapter in {"leave_request", "leave"}:
        values = requester_role_values(entity, values, record_subject(entity, row, native))
    try:
        pinned = row.form_version if row and entity.view_settings.get("internal_correspondence") else None
        return compute(entity_fields(entity, row.subtype if row else None, version=pinned), values, strict=False)
    except ValidationError:
        return values


def record_status(entity, row, native, definition_settings=None):
    source = record_source(entity)
    if source is not None:
        return source.status(native) if native is not None else None
    if entity.adapter == "leave":
        return native.status if native else None
    if entity.adapter in {"ticket", "task"} and native is not None:
        if getattr(native, "project_id", None) and native.state_id:
            return native.state.group
        return native.status
    code = (definition_settings or {}).get("status_field")
    return (row.data or {}).get(code) if row and code else None


def record_subject(entity, row, native, definition_settings=None, values=None):
    """The person a record is about: leave owner, else a configured user field, else creator."""
    source = record_source(entity)
    if source is not None:
        return source.subject(native) if native is not None else None
    if entity.adapter == "leave" and native is not None:
        return native.user
    code = (definition_settings or {}).get("subject_field")
    if code and values and values.get(code):
        value = values[code][0] if isinstance(values[code], list) else values[code]
        found = User.objects.filter(id=value).first()
        if found:
            return found
    creator = getattr(native or row, "created_by", None)
    return creator


def record_title(entity, row, native):
    source = record_source(entity)
    if source is not None:
        return source.title(native) if native is not None else entity.title
    if native is not None:
        for name in ("name", "title", "reason"):
            if getattr(native, name, ""):
                return str(getattr(native, name))
    if row is not None:
        value = (row.data or {}).get(entity.title_field)
        if isinstance(value, str) and value:
            return value
        return row.number
    return entity.title


# ---------------------------------------------------------------- people


def is_absent(user, workspace, now=None):
    now = now or timezone.now()
    return UserAbsence.objects.filter(
        workspace=workspace, user=user, status=UserAbsence.Status.SCHEDULED, starts_at__lte=now, ends_at__gt=now
    ).exists()


def unit_delegate(unit, workspace, now=None):
    """Highest-priority active delegate of a unit who is a member and not absent."""
    members = set(_members(workspace).values_list("member_id", flat=True))
    for row in OrganizationUnitDelegate.objects.filter(unit=unit, is_active=True).select_related("user"):
        if row.user_id in members and row.user_id != unit.manager_id and not is_absent(row.user, workspace, now):
            return row.user
    return None


def managers_of(user, workspace):
    """``(unit, direct_manager_id, upper_manager_id)`` for the first of the person's units."""
    chains = manager_chains(user, workspace)
    if not chains:
        return None, None, None
    unit, chain = next(((u, c) for u, c in chains if c), chains[0])
    direct = chain[0] if chain else None
    upper = chain[1] if len(chain) > 1 else None
    return unit, direct, upper


def acting_delegate(user, workspace, now=None):
    """The person currently substituting ``user`` as a unit manager, if any."""
    for item in delegation_context(workspace, now).values():
        if item["manager_id"] == user.id:
            return User.objects.filter(id=item["user_id"]).first()
    return None


def resolve_assignee(step, *, workspace, subject, values, now=None, entity=None, subtype=None):
    """Who is responsible for a step.

    Returns ``{"assignee": User|None, "candidates": [ids], "reason": text,
    "error": text|None}``. Order of rules: specific user, organizational role,
    user field of the record, direct manager of the record's person, upper
    manager. A missing manager falls back to the unit's delegate; nothing ever
    falls back to an administrator or a random user.
    """
    now = now or timezone.now()
    rule = step.get("assignee") or {}
    kind = rule.get("type") or "none"
    result = {"assignee": None, "candidates": [], "reason": "", "error": None}
    if step.get("type") == "end" or kind == "none":
        return result
    if kind == "user":
        user = User.objects.filter(id=rule.get("user_id"), is_active=True).first()
        if not user or not _members(workspace).filter(member=user).exists():
            result["error"] = "کاربر مسئول این مرحله دیگر عضو فعال شرکت نیست."
            return result
        result.update(assignee=user, reason="کاربر مشخص‌شده در تعریف مرحله")
    elif kind == "subject":
        if subject is None:
            result["error"] = "فرد این رکورد مشخص نیست."
            return result
        result.update(assignee=subject, reason="فرد رکورد")
    elif kind == "record_field":
        raw = values.get(rule.get("field") or "")
        if empty(raw) and entity is not None:
            fields = entity_fields(entity, subtype)
            field = fields.get(rule.get("field"))
            if recipient_field(entity, field) and not form_requires(field, values, fields):
                result["reason"] = "گیرنده در فرم اختیاری است و انتخاب نشده؛ مسئول خودکار تعیین نشد."
                return result
        ids = [str(item) for item in (raw if isinstance(raw, list) else [raw] if raw else [])]
        users = list(
            User.objects.filter(
                id__in=ids,
                is_active=True,
                member_workspace__workspace=workspace,
                member_workspace__is_active=True,
                member_workspace__deleted_at__isnull=True,
            ).distinct()
        )
        if not users:
            result["error"] = "فیلد مسئول این رکورد خالی است؛ ابتدا مسئول را در فرم مشخص کنید."
            return result
        if len(users) == 1:
            result.update(assignee=users[0], reason="فیلد مسئول رکورد")
        else:
            result.update(candidates=sorted(str(u.id) for u in users), reason="مسئولان ثبت‌شده در رکورد")
    elif kind == "role":
        role = OrganizationRole.objects.filter(workspace=workspace, id=rule.get("role_id"), is_active=True).first()
        if not role:
            result["error"] = "نقش مسئول این مرحله فعال نیست."
            return result
        ids = set(
            UserOrganizationRole.objects.filter(
                workspace=workspace, role=role, is_active=True, user__is_active=True
            ).values_list("user_id", flat=True)
        ) & set(_members(workspace).values_list("member_id", flat=True))
        present = sorted(str(uid) for uid in ids if not is_absent(User(id=uid), workspace, now))
        if not present:
            result["error"] = f"هیچ کاربر فعال و حاضری نقش «{role.name}» را ندارد."
            return result
        result.update(candidates=present, reason=f"گروه نقش «{role.name}»")
    elif kind in {"direct_manager", "upper_manager"}:
        if subject is None:
            result["error"] = "فرد این رکورد مشخص نیست و مدیر او قابل تعیین نیست."
            return result
        unit, direct, upper = managers_of(subject, workspace)
        found = direct if kind == "direct_manager" else upper
        label = "مدیر مستقیم" if kind == "direct_manager" else "مدیر بالادست"
        if found is None:
            delegate = unit_delegate(unit, workspace, now) if unit is not None and kind == "direct_manager" else None
            if delegate:
                result.update(assignee=delegate, reason=f"واحد «{unit.title}» مدیر ندارد؛ جانشین واحد جایگزین شد")
            else:
                name = unit.title if unit is not None else "این فرد"
                result["error"] = f"برای واحد {name} {label} یا جانشین فعالی تعریف نشده است."
            return result
        manager = User.objects.filter(id=found[0], is_active=True).first()
        if manager is None or not _members(workspace).filter(member=manager).exists():
            result["error"] = f"{label} واحد {found[1].title} عضو فعال شرکت نیست."
            return result
        result.update(assignee=manager, reason=f"{label} ({found[1].title})")
    assignee = result["assignee"]
    if (
        assignee is not None
        and is_absent(assignee, workspace, now)
        and step.get("absence_policy", "delegate") == "delegate"
    ):
        delegate = acting_delegate(assignee, workspace, now)
        if delegate:
            result.update(
                assignee=delegate,
                reason=(
                    f"{result['reason']}؛ {user_name(assignee)} غایب است و جانشین او ({user_name(delegate)}) جایگزین شد"
                ),
            )
        else:
            result["reason"] = f"{result['reason']}؛ {user_name(assignee)} غایب است و جانشین فعالی ندارد"
    return result


def target_for(assignee, start, minutes, workspace):
    """Deadline in the assignee's free working time (company calendar for groups)."""
    if not minutes:
        return None
    return add_deadline_time(assignee, start, minutes, workspace)


def add_deadline_time(assignee, start, minutes, workspace):
    """Use the same availability policy for starts, resumes and extensions."""
    if assignee is not None:
        return add_available_time(assignee, start, minutes, workspace)
    return add_working_time(company_calendar_user(), start, minutes, workspace)


def deadline_minutes_between(assignee, start, end, workspace):
    if assignee is not None:
        return available_minutes_between(assignee, start, end, workspace)
    return working_minutes_between(company_calendar_user(), start, end, workspace)


def calendar_user(step_run):
    return step_run.assignee or company_calendar_user()


# ---------------------------------------------------------------- runtime state


def current_step(instance):
    if instance.entity.view_settings.get("internal_correspondence"):
        return steps_of(instance.version.graph).get(instance.current_step) or {}
    return steps_of(form_graph(instance.definition, instance.version.graph)).get(instance.current_step) or {}


def active_run(instance):
    return instance.step_runs.filter(status=WorkflowStepRun.Status.ACTIVE).select_related("assignee").first()


def remaining_minutes(step_run, workspace, now=None):
    if not step_run.target_at:
        return None
    moment = step_run.paused_at or now or timezone.now()
    if moment >= step_run.target_at:
        return 0
    return deadline_minutes_between(step_run.assignee, moment, step_run.target_at, workspace)


def reminder_threshold(step, step_run):
    """Remaining working minutes at which the "near due" reminder fires (None: never)."""
    reminder = step.get("reminder") or {}
    if not reminder or not step_run.target_minutes:
        return None
    if reminder.get("type") == "percent":
        return step_run.target_minutes * (100 - reminder["value"]) // 100
    return reminder.get("value")


def deadline_state(step, step_run, workspace, now=None):
    now = now or timezone.now()
    if step_run is None or not step_run.target_at:
        return {"near_due": False, "overdue": False, "remaining_minutes": None}
    overdue = not step_run.paused_at and now > step_run.target_at
    remaining = remaining_minutes(step_run, workspace, now)
    threshold = reminder_threshold(step, step_run)
    near = not overdue and threshold is not None and remaining is not None and remaining <= threshold
    return {"near_due": near, "overdue": overdue, "remaining_minutes": remaining}


def needs_reminder(step, step_run, workspace, now):
    """Pure predicate used by the periodic task and by tests."""
    if step_run.status != WorkflowStepRun.Status.ACTIVE or step_run.reminded_at or step_run.paused_at:
        return False
    state = deadline_state(step, step_run, workspace, now)
    return state["near_due"] or state["overdue"]


def due_reminder_runs(now=None):
    now = now or timezone.now()
    rows = (
        WorkflowStepRun.objects.filter(
            status=WorkflowStepRun.Status.ACTIVE,
            reminded_at__isnull=True,
            paused_at__isnull=True,
            target_at__isnull=False,
            instance__status=WorkflowInstance.Status.RUNNING,
        )
        .select_related("instance__workspace", "instance__version", "instance__entity", "assignee")
        .order_by("target_at")
    )
    return [
        row
        for row in rows
        if needs_reminder(
            steps_of(row.instance.version.graph).get(row.step_code) or {}, row, row.instance.workspace, now
        )
    ]


def has_delay_report(step_run):
    return bool(step_run.target_at) and step_run.delay_reports.filter(target_at=step_run.target_at).exists()


def actor_role(actor, step_run, workspace, now=None):
    """ "assignee", "candidate", "delegate" or None."""
    if step_run is None:
        return None
    instance = step_run.instance
    rule = (
        (steps_of(instance.version.graph).get(step_run.step_code) or {}).get("assignee", {})
        if instance.entity.adapter in {"leave_request", "leave"} or instance.entity.view_settings.get("internal_correspondence")
        else {}
    )
    if rule.get("type") == "role":
        eligible = UserOrganizationRole.objects.filter(
            workspace=workspace,
            user=actor,
            is_active=True,
            role_id=rule.get("role_id"),
            role__workspace=workspace,
            role__is_active=True,
            role__deleted_at__isnull=True,
            user__is_active=True,
            user__member_workspace__workspace=workspace,
            user__member_workspace__is_active=True,
            user__member_workspace__deleted_at__isnull=True,
        ).exists()
        return "candidate" if eligible and not is_absent(actor, workspace, now) else None
    if step_run.assignee_id == actor.id:
        return "assignee"
    if step_run.assignee_id is None and str(actor.id) in (step_run.candidate_ids or []):
        return "candidate"
    if step_run.assignee_id:
        delegate = acting_delegate(step_run.assignee, workspace, now)
        if delegate and delegate.id == actor.id:
            return "delegate"
    return None


def can_reassign(actor, instance, step_run, request=None):
    if instance.entity.adapter in {"leave_request", "leave"}:
        return False
    if step_run is None or not has_permission(actor, instance.workspace, "Workflow.Reassign", request=request):
        return False
    if has_permission(actor, instance.workspace, "Workflow.ViewAll", request=request):
        return True
    people = [person for person in (step_run.assignee, instance.subject) if person is not None]
    return any(management_relation(actor, person, instance.workspace, request=request) for person in people)


def extension_approver_ok(actor, extension, workspace, request=None, now=None):
    """Only the direct manager of the step assignee, or that manager's active delegate."""
    if extension.step_run.instance.entity.adapter in {"ticket", "task"}:
        from .ticket_core import approver_ok

        return approver_ok(actor, extension, workspace, request, now)
    owner = extension.step_run.assignee or extension.requested_by
    if owner is None or actor.id == owner.id:
        return False
    if management_relation(actor, owner, workspace, request=request) == "direct":
        return True
    _, direct, _ = managers_of(owner, workspace)
    if direct is None:
        return False
    manager = User(id=direct[0])
    delegate = acting_delegate(manager, workspace, now)
    return bool(delegate and delegate.id == actor.id)


def transition_matches(row, values, fields):
    """An absent form input never implicitly satisfies an approval condition."""
    referenced = _safe_fields(row.get("condition"))
    if any(code not in fields or not fields[code].get("is_active") for code in referenced):
        return False
    return condition(row.get("condition"), values, fields)


def transition_available(instance, row, values, actor=None, now=None):
    fields = runtime_fields(instance)
    step = steps_of(instance.version.graph).get(row["from"], {})
    candidates = transitions_from(instance.version.graph, row["from"]) if step.get("ordered_exits") or row.get("default") else [row]
    if instance.entity.view_settings.get("internal_correspondence"):
        # A monetary default competes only with forward decisions. Reject and return remain available.
        if row.get("kind") in FORWARD_KINDS:
            candidates = [edge for edge in candidates if edge.get("kind") in FORWARD_KINDS]
        else:
            candidates = [row]
    live = supports_field_actions(instance.entity) and any(
        workflow_fields.has_live_operand(edge.get("condition")) for edge in candidates
    )
    run = active_run(instance) if live else None
    assignee = run.assignee if run else None
    now = now or timezone.now()

    def matches(edge):
        if not instance.entity.view_settings.get("internal_correspondence") and not _safe_fields(edge.get("condition")).issubset(fields):
            edge = form_graph(instance.definition, {"steps": [], "transitions": [edge]})["transitions"][0]
        effective = {**edge, "condition": workflow_fields.live_rule(
            edge.get("condition"), values, instance.workspace, actor, assignee, now
        )} if live else edge
        return transition_matches(effective, values, fields)

    winner = next((edge for edge in candidates if matches(edge)), None)
    return bool(winner and winner.get("code") == row.get("code"))


def completion_held(instance):
    if instance.entity.adapter not in {"ticket", "task"} or current_step(instance).get("status_code") != "done":
        return False
    decision = instance.decisions.exclude(transition_code="").order_by("-created_at", "-id").first()
    return bool(decision and decision.to_step == instance.current_step and decision.data.get("trigger") == "ticket.work_recorded")


def visited_steps(instance):
    return set(instance.step_runs.values_list("step_code", flat=True))


def allowed_transitions(instance, step_run, actor, values, now=None):
    """Transitions the actor may run now; the server re-checks each one on submit."""
    if instance.status != WorkflowInstance.Status.RUNNING or step_run is None:
        return []
    if actor_role(actor, step_run, instance.workspace, now) is None:
        return []
    visited = visited_steps(instance)
    source = record_source(instance.entity)
    held = completion_held(instance)
    result = []
    for row in transitions_from(instance.version.graph, instance.current_step):
        if row.get("auto") and not held:
            continue
        # The record owns this move (e.g. "sign and submit" of a leave request).
        if source is not None and source.blocks_transition(instance, row):
            continue
        if row.get("kind") == "return" and not return_available(instance, row, visited):
            continue
        if not transition_available(instance, row, values, actor, now):
            continue
        result.append(row)
    return result


def missing_required(instance, step, values):
    fields = runtime_fields(instance)
    if not instance.entity.view_settings.get("internal_correspondence"):
        step = form_graph(instance.definition, {"steps": [step]})["steps"][0]
    return {
        code: f"تکمیل فیلد «{fields.get(code, {}).get('title', code)}» پیش از ادامه الزامی است."
        for code in step.get("required_fields") or []
        if empty(values.get(code))
        and code in fields
        and fields[code].get("is_active")
        and not fields[code].get("hidden_from_form")
        and not fields[code].get("config", {}).get("hidden")
        and condition(fields[code].get("config", {}).get("visible_if"), values, fields)
        and not (recipient_field(instance.entity, fields.get(code)) and not form_requires(fields[code], values, fields))
    }


def changed_values(step_run, values):
    before = step_run.entry_values or {}
    return {
        code: {"before": before.get(code), "after": value}
        for code, value in values.items()
        if before.get(code) != value
    }


def is_participant(entity, record_id, actor, request=None, now=None):
    """Whether ``actor`` takes part in this record's workflow, so may read the record.

    Participants are the people a step was assigned to (directly, as a group
    member or as the acting delegate) and the manager who must decide a pending
    extension. This only widens *reading*: every write still goes through the
    record's own permission and visibility rules.
    """
    if actor is None or not getattr(actor, "is_authenticated", False):
        return False
    from .project_visibility import workflow_project_visible

    try:
        if not workflow_project_visible(entity, record_id, actor):
            return False
        instance = instance_for(entity, record_id)
    except (ValueError, DjangoValidationError):
        return False
    if instance is None:
        return False
    workspace = instance.workspace
    runs = list(instance.step_runs.all())
    if any(run.assignee_id == actor.id or str(actor.id) in (run.candidate_ids or []) for run in runs):
        return True
    active = next((run for run in runs if run.status == WorkflowStepRun.Status.ACTIVE), None)
    if active and actor_role(actor, active, workspace, now):
        return True
    # Anyone who already decided something here (e.g. approved an extension) keeps read access.
    if WorkflowDecision.objects.filter(instance=instance, actor=actor).exists():
        return True
    if WorkflowExtension.objects.filter(step_run__instance=instance, decided_by=actor).exists():
        return True
    pending = WorkflowExtension.objects.filter(
        step_run__instance=instance, status=WorkflowExtension.Status.PENDING
    ).select_related("step_run__assignee", "requested_by")
    return any(extension_approver_ok(actor, row, workspace, request, now) for row in pending)


def instance_for(entity, record_id, *, active_only=False):
    rows = WorkflowInstance.objects.filter(entity=entity, record_id=record_id).select_related(
        "version", "definition", "entity", "workspace", "subject"
    )
    if active_only:
        rows = rows.filter(status__in=[WorkflowInstance.Status.RUNNING, WorkflowInstance.Status.ERROR])
    return rows.order_by("-created_at").first()


def step_field_lock(entity, record_id, submitted, old, actor=None):
    """Enforce stage field locks; authorized ticket status edits remain independent."""
    if not submitted:
        return {}
    instance = instance_for(entity, record_id, active_only=True)
    if instance is None or instance.status != WorkflowInstance.Status.RUNNING:
        return {}
    step = current_step(instance)
    status_codes = {
        code
        for code, field in entity_fields(entity, instance.definition.subtype).items()
        if field.get("binding", {}).get("source") in {"work_status", "state_id", "status"}
    }
    if not entity.adapter:
        status_codes.add(status_field(entity, version_settings(instance.version)))
    errors = {}
    fields = entity_fields(entity, instance.definition.subtype)
    for code, value in submitted.items():
        if value == old.get(code):
            continue
        if code in status_codes and manual_ticket_status(entity):
            candidate_steps = [step for step in steps_of(instance.version.graph).values() if step.get("entry_condition")]
            if candidate_steps:
                from plane.utils.work_statuses import state_status_code
                from plane.db.models import State

                _, native = record_parts(entity, record_id)
                semantic = value
                if native and native.project_id:
                    try:
                        state = State.objects.filter(project_id=native.project_id, pk=value).first()
                    except (ValueError, DjangoValidationError):
                        state = None
                    semantic = state_status_code(state) if state else value
                run = active_run(instance)
                for destination in candidate_steps:
                    if destination.get("status_code") == semantic:
                        message = workflow_fields.entry_problem(
                            destination, {**old, **submitted}, fields, instance.workspace,
                            actor, run.assignee if run else None, timezone.now(),
                        )
                        if message:
                            errors[code] = message
                            break
            continue
        if code in status_codes and not status_input_allowed(instance, code, value):
            errors[code] = "وضعیت این رکورد را گردش‌کار تعیین می‌کند؛ از دکمه‌های اقدام گردش‌کار استفاده کنید."
        elif step.get("lock_fields") and code not in (step.get("editable_fields") or []):
            errors[code] = f"این فیلد در مرحلهٔ «{step.get('title', instance.current_step)}» قابل ویرایش نیست."
    return errors


def status_driven(instance):
    """A published outgoing status condition accepts normal status input."""
    fields = runtime_fields(instance)
    codes = {
        code
        for code, field in fields.items()
        if field.get("binding", {}).get("source") in {"work_status", "state_id", "status"}
    }
    if not instance.entity.adapter:
        codes.add(status_field(instance.entity, version_settings(instance.version)))
    return any(
        codes.intersection(_safe_fields(row.get("condition")))
        for row in transitions_from(instance.version.graph, instance.current_step)
    )


def manual_ticket_status(entity):
    """Ticket statuses follow record permissions independently of stage field locks."""
    return entity.adapter in {"ticket", "task"} and entity.view_settings.get("internal_correspondence") is not True


def status_input_allowed(instance, code, value):
    # Record/field permissions and valid status values are checked by the write path.
    if manual_ticket_status(instance.entity):
        return True
    if not status_driven(instance):
        return False
    row, native = record_parts(instance.entity, instance.record_id)
    if instance.entity.adapter in {"ticket", "task"}:
        from plane.db.models import State
        from plane.utils.work_statuses import WORK_STATUSES, state_status_code

        if getattr(native, "project_id", None):
            try:
                state = State.objects.filter(project_id=native.project_id, pk=value).first()
            except (ValueError, DjangoValidationError):
                state = None
            if state:
                value = state_status_code(state)
        terminal = {key for key, _, group in WORK_STATUSES if group in {"completed", "cancelled"}}
        if value not in terminal and current_step(instance).get("type") != "approval":
            return True
    else:
        return True
    values = record_values(instance.entity, row, native)
    values[code] = value
    return any(
        code in _safe_fields(edge.get("condition")) and transition_available(instance, edge, values)
        for edge in transitions_from(instance.version.graph, instance.current_step)
    )


def referral_transitions(instance):
    row, native = record_parts(instance.entity, instance.record_id)
    values = record_values(instance.entity, row, native)
    return [
        edge
        for edge in transitions_from(instance.version.graph, instance.current_step)
        if not edge.get("auto")
        and edge.get("kind") in {"advance", "refer", "return"}
        and (edge.get("kind") != "return" or return_available(instance, edge))
        and transition_available(instance, edge, values)
    ]


def return_available(instance, edge, visited=None):
    """Return to a visited stage, possibly through configured correction stages."""
    visited = visited if visited is not None else visited_steps(instance)
    steps = steps_of(instance.version.graph)
    pending, checked = deque([edge.get("to")]), set()
    while pending:
        code = pending.popleft()
        if code in visited:
            return True
        if code in checked or steps.get(code, {}).get("type") != "normal":
            continue
        checked.add(code)
        pending.extend(
            row["to"]
            for row in transitions_from(instance.version.graph, code)
            if row.get("kind") in {"advance", "refer", "return"}
        )
    return False


def published_version(definition):
    return definition.versions.filter(status=WorkflowVersion.Status.PUBLISHED).first()


def definition_for(entity, subtype=None, kind=None, *, project_id=None):
    """Choose a published project route first, then the workspace fallback."""
    kinds = [kind] if kind else [WorkflowDefinition.Kind.FAST_PATH, WorkflowDefinition.Kind.STANDARD]
    projects = [project_id, None] if project_id else [None]
    for project in projects:
        for scope in ([subtype] if subtype else []) + [None]:
            for wanted in kinds:
                row = WorkflowDefinition.objects.filter(
                    entity=entity, subtype=scope, project_id=project, kind=wanted, is_active=True
                ).first()
                if row and published_version(row):
                    return row
    return None


# ---------------------------------------------------------------- dry run


def simulate(definition, graph, values, *, subject=None, creator=None, actor=None, now=None, from_step=None):
    """Walk the graph with sample values without saving anything.

    At each step the first automatic transition whose condition holds is taken,
    otherwise the first forward (approve/advance/end) transition whose
    condition holds. The walk stops at an end step, a dead end, or after the
    automatic-step cap.
    """
    now = now or timezone.now()
    workspace = definition.workspace
    values = dict(values or {})
    if creator is not None:
        values.setdefault("__record_creator", str(creator.pk))
    uses_requester_context = any(
        {"__requester_roles", "requester"} & _safe_fields(edge.get("condition"))
        for edge in graph.get("transitions", [])
    )
    if definition.entity.adapter in {"leave_request", "leave"} and uses_requester_context and subject is None:
        raise ValidationError({"subject": "برای بررسی شرط کاربر یا نقش متقاضی، شخص نمونه را انتخاب کنید."})
    values = requester_role_values(definition.entity, values, subject)
    fields = entity_fields(definition.entity, definition.subtype)
    try:
        values = compute(fields, dict(values or {}), strict=False)
    except ValidationError:
        values = dict(values or {})
    graph = form_graph(definition, graph)
    steps = steps_of(graph)
    step = steps.get(from_step) if from_step else start_step(graph)
    path, moment, guard = [], now, 0
    actor = actor or creator
    previous_assignee = subject
    limit = max(len(steps) * 2, max_auto_steps())
    while step is not None and guard <= limit:
        guard += 1
        error = workflow_fields.entry_problem(step, values, fields, workspace, actor, previous_assignee, moment)
        if error:
            path.append({"step": step["code"], "title": step["title"], "type": step["type"], "error": error})
            break
        if definition.entity.adapter in {"ticket", "task"} and step.get("status_code"):
            for code, field in fields.items():
                if field["binding"].get("source") in {"work_status", "status", "state_id"}:
                    values[code] = step["status_code"]
        resolved = resolve_assignee(
            step,
            workspace=workspace,
            subject=subject,
            values=values,
            now=moment,
            entity=definition.entity,
            subtype=definition.subtype,
        )
        target = None
        if step.get("target_minutes") and not resolved["error"]:
            target = target_for(resolved["assignee"], moment, step["target_minutes"], workspace)
        previous_assignee = resolved["assignee"]
        changes = []
        if step.get("field_actions") and not resolved["error"]:
            for code, before, after in workflow_fields.action_values(
                step, "enter", values, fields, workspace, actor, previous_assignee, moment
            ):
                values[code] = after
                changes.append({"field": fields[code]["title"], "before": before, "after": after, "phase": "enter"})
        path.append(
            {
                "step": step["code"],
                "title": step.get("title", step["code"]),
                "type": step.get("type"),
                "status_code": step.get("status_code"),
                "assignee": _person(resolved["assignee"]),
                "candidates": [_person(u) for u in User.objects.filter(id__in=resolved["candidates"])],
                "assignment_reason": resolved["reason"],
                "error": resolved["error"],
                "entered_at": iso(moment, workspace),
                "target_at": iso(target, workspace),
                "target_text": fa_moment(target, workspace),
                "field_changes": changes,
            }
        )
        if step.get("type") == "end" or resolved["error"]:
            break
        rows = transitions_from(graph, step["code"])
        def matches(row):
            if definition.entity.adapter not in {"ticket", "task"}:
                return transition_matches(row, values, fields)
            resolved_rule = workflow_fields.live_rule(row.get("condition"), values, workspace, actor, previous_assignee, moment)
            return transition_matches({**row, "condition": resolved_rule}, values, fields)

        usable = [row for row in rows if matches(row)]
        if any(row.get("default") for row in rows):
            usable = [row for row in usable if not row.get("default")] or usable
        path[-1]["conditions"] = [{"title": row.get("label") or row["code"], "matches": row in usable} for row in rows]
        chosen = (usable[0] if usable else None) if step.get("ordered_exits") else next(
            (row for row in usable if row.get("auto")), None
        ) or next(
            (row for row in usable if row.get("kind") in FORWARD_KINDS), None
        )
        if chosen is None:
            path[-1]["error"] = "با این مقادیر هیچ انتقال رو به جلویی از این مرحله برقرار نیست."
            break
        path[-1]["transition"] = {
            "code": chosen.get("code"),
            "label": chosen.get("label"),
            "auto": bool(chosen.get("auto")),
        }
        if step.get("field_actions"):
            for code, before, after in workflow_fields.action_values(
                step, "exit", values, fields, workspace, actor, previous_assignee, moment
            ):
                values[code] = after
                changes.append({"field": fields[code]["title"], "before": before, "after": after, "phase": "exit"})
        moment = target or moment
        step = steps.get(chosen.get("to"))
    if guard > limit:
        path[-1]["error"] = f"شبیه‌سازی پس از {fa_number(limit)} گام متوقف شد؛ مسیر به پایان نمی‌رسد."
    return path


def _person(user):
    return {"id": str(user.id), "name": user_name(user)} if user else None


# ---------------------------------------------------------------- serialization


def serialize_version(version, workspace=None):
    workspace = workspace or version.definition.workspace
    return {
        "id": str(version.id),
        "number": version.number,
        "status": version.status,
        "graph": form_graph(version.definition, version.graph),
        "settings_snapshot": version.settings_snapshot,
        "change_note": version.change_note,
        "published_at": iso(version.published_at, workspace),
        "published_by": _person(version.published_by),
        "is_editable": version.status == WorkflowVersion.Status.DRAFT,
    }


def serialize_definition(definition, *, with_versions=True):
    data = {
        "id": str(definition.id),
        "entity": definition.entity.code,
        "subtype": definition.subtype.code if definition.subtype else None,
        "project": str(definition.project_id) if definition.project_id else None,
        "title": definition.title,
        "kind": definition.kind,
        "is_active": definition.is_active,
        "settings": definition.settings,
    }
    if with_versions:
        data["versions"] = [serialize_version(row, definition.workspace) for row in definition.versions.all()]
    return data


def serialize_run(step_run, step, workspace, now=None):
    if step_run is None:
        return None
    state = deadline_state(step, step_run, workspace, now)
    return {
        "id": str(step_run.id),
        "step": step_run.step_code,
        "title": step_run.step_title,
        "assignee": _person(step_run.assignee),
        "candidates": [_person(u) for u in User.objects.filter(id__in=step_run.candidate_ids or [])],
        "assignment_reason": step_run.assignment_reason,
        "entered_at": iso(step_run.entered_at, workspace),
        "target_at": iso(step_run.target_at, workspace),
        "target_text": fa_moment(step_run.target_at, workspace),
        "paused": bool(step_run.paused_at),
        "pause_kind": step_run.pause_kind,
        **state,
        "has_delay_report": has_delay_report(step_run),
    }


def serialize_extension(row, workspace):
    return {
        "id": str(row.id),
        "scope": row.scope,
        "status": row.status,
        "requested_by": _person(row.requested_by),
        "previous_target_at": iso(row.previous_target_at, workspace),
        "previous_target_text": fa_moment(row.previous_target_at, workspace),
        "requested_target_at": iso(row.requested_target_at, workspace),
        "requested_target_text": fa_moment(row.requested_target_at, workspace),
        "reason": row.reason,
        "decided_by": _person(row.decided_by),
        "decision_reason": row.decision_reason,
        "created_at": iso(row.created_at, workspace),
    }


def timeline(instance):
    """Decisions of this record's workflow history, oldest first (all versions)."""
    workspace = instance.workspace
    rows = (
        instance.decisions.model.objects.filter(
            instance__entity=instance.entity, instance__record_id=instance.record_id
        )
        .select_related("actor")
        .order_by("created_at", "id")
    )
    from .workflow_history import enrich_history

    return enrich_history(
        instance,
        [
            {
                "id": str(row.id),
                "kind": row.kind,
                "transition": row.transition_code,
                "from_step": row.from_step,
                "to_step": row.to_step,
                "actor": _person(row.actor),
                "version": row.version_number,
                "reason": row.reason,
                "changed_values": row.changed_values,
                "data": row.data,
                "at": iso(row.created_at, workspace),
                "at_text": fa_moment(row.created_at, workspace),
            }
            for row in rows
        ],
    )


FAST_PATH_TICKET_TITLES = {"پشتیبانی نرم افزار", "حل پشتیبانی", "با پشتیبانی حل شد", "تماس تلفنی"}


def is_fast_path_ticket_type(subtype=None, native=None):
    return bool(
        (
            subtype
            and (
                subtype.code in {"support-solved", "phone-call", "ticket-support-solved", "ticket-phone"}
                or subtype.title in FAST_PATH_TICKET_TITLES
            )
        )
        or (native and native.type_id and native.type.name in FAST_PATH_TICKET_TITLES)
    )


def requires_support_activity(instance, row=None, native=None):
    """Support-resolved and telephone tickets need a confirmed interval before closure."""
    if instance.definition.kind != WorkflowDefinition.Kind.FAST_PATH:
        return False
    if row is None and native is None:
        row, native = record_parts(instance.entity, instance.record_id)
    subtype = row.subtype if row else None
    return is_fast_path_ticket_type(subtype, native)


def instance_payload(instance, actor, request=None, now=None):
    now = now or timezone.now()
    workspace = instance.workspace
    step = current_step(instance)
    run = active_run(instance) if instance.status == WorkflowInstance.Status.RUNNING else None
    row, native = record_parts(instance.entity, instance.record_id)
    values = record_values(instance.entity, row, native) if (row or native) else {}
    role = actor_role(actor, run, workspace, now)
    transitions = allowed_transitions(instance, run, actor, values, now)
    overdue = bool(run and deadline_state(step, run, workspace, now)["overdue"])
    pending = (
        WorkflowExtension.objects.filter(step_run=run, status=WorkflowExtension.Status.PENDING).first() if run else None
    )
    fast = instance.definition.kind == WorkflowDefinition.Kind.FAST_PATH
    subtype = row.subtype if row else None
    support_activity_required = requires_support_activity(instance, row, native)
    customers = []
    if support_activity_required and native:
        from .ticket_core import customers_of

        customers = customers_of(native, actor, request)
    actions = {
        "transitions": [
            {
                "code": t.get("code"),
                "label": t.get("label") or TRANSITION_KINDS.get(t.get("kind"), ""),
                "kind": t.get("kind"),
                "to": t.get("to"),
                "reason_required": t.get("kind") in REASON_KINDS or bool(t.get("reason_required")),
                "requires_signature": instance.entity.adapter == "leave_request" and requires_signature(step, t),
                "blocked": overdue and t.get("kind") in FORWARD_KINDS and not has_delay_report(run),
            }
            for t in transitions
        ],
        "can_pause": bool(run and role and not run.paused_at and (step.get("pause") or {})),
        "pause_kinds": [k for k, allowed in (step.get("pause") or {}).items() if allowed and k in PAUSE_KINDS],
        "can_resume": bool(run and role and run.paused_at),
        "can_report_delay": bool(run and role and overdue),
        "can_request_extension": bool(run and role in {"assignee", "delegate"} and run.target_at and pending is None),
        "can_decide_extension": bool(pending and extension_approver_ok(actor, pending, workspace, request, now)),
        "can_reassign": bool(run and can_reassign(actor, instance, run, request)),
        "can_contact_resolve": bool(fast and run and role and step.get("type") != "end"),
        "can_to_standard": bool(
            fast
            and run
            and role
            and definition_for(
                instance.entity,
                _subtype(instance),
                WorkflowDefinition.Kind.STANDARD,
                project_id=getattr(native, "project_id", None),
            )
        ),
        "can_migrate": has_permission(actor, workspace, "Workflow.Migrate", request=request)
        and instance.status in {WorkflowInstance.Status.RUNNING, WorkflowInstance.Status.ERROR},
        "can_cancel": can_cancel(actor, instance),
    }
    steps = steps_of(instance.version.graph)
    migration_target = None
    if actions["can_migrate"]:
        latest = published_version(instance.definition)
        if latest is not None and latest.id != instance.version_id:
            migration_target = {
                "id": str(latest.id),
                "number": latest.number,
                "steps": [{"code": code, "title": s.get("title", code)} for code, s in steps_of(latest.graph).items()],
            }
    return {
        "id": str(instance.id),
        "record_id": str(instance.record_id),
        "migration_target": migration_target,
        "status": instance.status,
        "revision": instance.revision,
        "error_message": instance.error_message,
        "definition": {
            "id": str(instance.definition_id),
            "title": instance.definition.title,
            "kind": instance.definition.kind,
            "subtype": subtype.code if subtype else None,
        },
        "version": {"id": str(instance.version_id), "number": instance.version.number},
        "current_step": {
            "code": instance.current_step,
            "title": step.get("title", instance.current_step),
            "type": step.get("type"),
        },
        "steps": [{"code": code, "title": s.get("title", code), "type": s.get("type")} for code, s in steps.items()],
        "next_steps": [
            {
                "code": edge.get("code"),
                "title": steps.get(edge.get("to"), {}).get("title") or "مرحلهٔ بعد",
                "label": edge.get("label") or TRANSITION_KINDS.get(edge.get("kind"), "انتقال"),
                "conditional": bool(edge.get("condition")),
            }
            for edge in transitions_from(instance.version.graph, instance.current_step)
        ]
        if instance.status == WorkflowInstance.Status.RUNNING
        else [],
        "run": serialize_run(run, step, workspace, now),
        "subject": _person(instance.subject),
        "target_at": iso(instance.target_at, workspace),
        "target_text": fa_moment(instance.target_at, workspace),
        "my_role": role,
        "actions": actions,
        "pending_extension": serialize_extension(pending, workspace) if pending else None,
        "extensions": [
            serialize_extension(row, workspace)
            for row in WorkflowExtension.objects.filter(step_run__instance=instance).select_related(
                "requested_by", "decided_by"
            )
        ],
        "timeline": timeline(instance),
        "contact_channels": contact_channels(workspace) if fast else [],
        "support_activity_required": support_activity_required,
        "customers": customers,
    }


def can_cancel(actor, instance):
    """Whether ``actor`` may cancel this active instance; only records whose source allows it."""
    if instance.status not in {WorkflowInstance.Status.RUNNING, WorkflowInstance.Status.ERROR}:
        return False
    if instance.entity.view_settings.get("internal_correspondence") is True:
        settings = version_settings(instance.version)
        allowed_steps = settings.get("withdraw_steps", [])
        if instance.current_step not in allowed_steps:
            return False
        if instance.decisions.filter(kind="approve").exists():
            return False
        code = settings.get("cancel_status") or "cancelled"
        return actor.id == instance.created_by_id and code in {
            item["code"] for item in status_options(instance.entity, settings)
        }
    source = record_source(instance.entity)
    if source is None:
        return False
    _, native = record_parts(instance.entity, instance.record_id)
    return native is not None and bool(source.can_cancel(actor, instance, native))


def _subtype(instance):
    row, _ = record_parts(instance.entity, instance.record_id)
    return row.subtype if row else None


def contact_channels(workspace):
    """Contact channels reuse the existing "ticket-source" lookup; a built-in list when it is absent."""
    rows = list(
        LookupValue.objects.filter(
            category__workspace=workspace, category__code="ticket-source", category__is_active=True, is_active=True
        ).order_by("position", "id")
    )
    if rows:
        return [{"code": row.code, "title": row.title} for row in rows]
    return [
        {"code": "phone", "title": "تلفن"},
        {"code": "onsite", "title": "حضوری"},
        {"code": "email", "title": "ایمیل"},
    ]


def can_view_instance(actor, instance, request=None):
    from .project_visibility import workflow_project_visible

    if not workflow_project_visible(instance.entity, instance.record_id, actor):
        return False
    workspace = instance.workspace
    if not has_permission(actor, workspace, "Workflow.View", request=request):
        return False
    if instance.entity.view_settings.get("internal_correspondence"):
        from .entity_records import record_queryset, permission

        if not permission(instance.entity, actor, "view", request):
            return False
        return record_queryset(instance.entity, actor, request).filter(id=instance.record_id).exists()
    if has_permission(actor, workspace, "Workflow.ViewAll", request=request):
        return True
    if instance.subject_id == actor.id:
        return True
    runs = instance.step_runs.all()
    if any(run.assignee_id == actor.id or str(actor.id) in (run.candidate_ids or []) for run in runs):
        return True
    run = next((r for r in runs if r.status == WorkflowStepRun.Status.ACTIVE), None)
    if run and actor_role(actor, run, workspace):
        return True
    people = [p for p in (instance.subject, run.assignee if run else None) if p is not None]
    return any(management_relation(actor, p, workspace, request=request) for p in people)


def can_view_error_instances(actor, workspace):
    from .task_policy import is_workspace_administrator
    from plane.db.models import OrganizationUnit, WorkspaceMember

    return bool(
        actor.is_authenticated
        and actor.is_active
        and WorkspaceMember.objects.filter(workspace=workspace, member=actor, is_active=True).exists()
        and (
            is_workspace_administrator(actor, workspace)
            or OrganizationUnit.objects.filter(workspace=workspace, manager=actor, is_active=True).exists()
        )
    )


def inbox(actor, workspace, request=None, now=None):
    """Steps waiting for me and extension requests I must decide."""
    from .project_visibility import workflow_project_visible

    now = now or timezone.now()
    delegated_for = [
        item["manager_id"] for item in delegation_context(workspace, now).values() if item["user_id"] == actor.id
    ]
    runs = (
        WorkflowStepRun.objects.filter(
            instance__workspace=workspace,
            instance__status=WorkflowInstance.Status.RUNNING,
            status=WorkflowStepRun.Status.ACTIVE,
        )
        .select_related("instance__entity", "instance__version", "assignee")
        .order_by("target_at", "entered_at")
    )
    steps = []
    for run in runs:
        if run.instance.entity.view_settings.get("internal_correspondence") and not can_view_instance(actor, run.instance, request):
            continue
        leave_role = (
            run.instance.entity.adapter in {"leave_request", "leave"}
            and (steps_of(run.instance.version.graph).get(run.step_code) or {}).get("assignee", {}).get("type")
            == "role"
        )
        if leave_role and not actor_role(actor, run, workspace, now):
            continue
        if not (
            leave_role
            or run.assignee_id == actor.id
            or run.assignee_id in delegated_for
            or (run.assignee_id is None and str(actor.id) in (run.candidate_ids or []))
        ):
            continue
        if run.instance.entity.view_settings.get("internal_correspondence") and not can_view_instance(actor, run.instance, request):
            continue
        if not workflow_project_visible(run.instance.entity, run.instance.record_id, actor):
            continue
        item = _inbox_item(run, workspace, now)
        if item is not None:
            steps.append(item)
    extensions = []
    for row in (
        WorkflowExtension.objects.filter(
            step_run__instance__workspace=workspace, status=WorkflowExtension.Status.PENDING
        )
        .exclude(step_run__instance__entity__adapter__in=["ticket", "task"])
        .select_related("step_run__instance__entity", "step_run__assignee", "requested_by")
    ):
        if row.step_run.instance.entity.view_settings.get("internal_correspondence") and not can_view_instance(
            actor, row.step_run.instance, request
        ):
            continue
        if workflow_project_visible(
            row.step_run.instance.entity, row.step_run.instance.record_id, actor
        ) and extension_approver_ok(actor, row, workspace, request, now):
            item = _inbox_item(row.step_run, workspace, now)
            if item is not None:
                extensions.append({**serialize_extension(row, workspace), **item})
    return {"steps": steps, "extensions": extensions, "can_view_errors": can_view_error_instances(actor, workspace)}


def _inbox_item(run, workspace, now):
    instance = run.instance
    try:
        row, native = record_parts(instance.entity, instance.record_id)
    except NotFound:
        return None
    if row is None and native is None:
        return None
    step = steps_of(instance.version.graph).get(run.step_code) or {}
    return {
        "instance_id": str(instance.id),
        "entity": instance.entity.code,
        "entity_title": instance.entity.title,
        "record_id": str(instance.record_id),
        "record_title": record_title(instance.entity, row, native),
        "step_title": run.step_title,
        "target_at": iso(run.target_at, workspace),
        "target_text": fa_moment(run.target_at, workspace),
        **deadline_state(step, run, workspace, now),
        **({"requester": user_name(instance.subject), "tracking": row.number if row else native.number,
            "approval": step.get("type") == "approval",
            "amount": str(row.data.get("cash_amount") or "") if row else ""}
           if instance.entity.view_settings.get("internal_correspondence") or instance.entity.adapter == "leave_request" else {}),
    }


def migration_preview(instance, version, step_map=None, now=None):
    """Read-only: what moving an active instance to ``version`` would change."""
    now = now or timezone.now()
    workspace = instance.workspace
    step_map = step_map or {}
    target_steps = steps_of(form_graph(version.definition, version.graph))
    mapped = step_map.get(instance.current_step) or instance.current_step
    problems = []
    if version.definition_id != instance.definition_id:
        problems.append("نسخهٔ مقصد متعلق به همین تعریف گردش‌کار نیست.")
    if version.status != WorkflowVersion.Status.PUBLISHED:
        problems.append("فقط به نسخهٔ منتشرشده می‌توان منتقل کرد.")
    if version.id == instance.version_id:
        problems.append("فرایند همین حالا روی این نسخه است.")
    step = target_steps.get(mapped)
    if step is None:
        problems.append(
            f"مرحلهٔ فعلی «{current_step(instance).get('title', instance.current_step)}» در نسخهٔ جدید نیست؛ "
            "مرحلهٔ مقصد را انتخاب کنید."
        )
    run = active_run(instance)
    current = current_step(instance)
    for code in sorted(visited_steps(instance) - set(target_steps)):
        problems.append(f"مرحلهٔ پیموده‌شدهٔ «{code}» در نسخهٔ جدید وجود ندارد؛ بازگشت به آن ممکن نخواهد بود.")
    before = {
        "version": instance.version.number,
        "step": instance.current_step,
        "assignee": _person(run.assignee) if run else None,
        "target_at": iso(run.target_at, workspace) if run else None,
    }
    after = None
    if step is not None:
        row, native = record_parts(instance.entity, instance.record_id)
        values = record_values(instance.entity, row, native) if (row or native) else {}
        resolved = resolve_assignee(
            step,
            workspace=workspace,
            subject=instance.subject,
            values=values,
            now=now,
            entity=instance.entity,
            subtype=version.definition.subtype,
        )
        if resolved["error"]:
            problems.append(resolved["error"])
        target = None
        if step.get("target_minutes") and not resolved["error"]:
            target = target_for(resolved["assignee"], now, step["target_minutes"], workspace)
        if step.get("status_code") != current.get("status_code"):
            problems.append("وضعیت رکورد در مرحلهٔ مقصد تغییر می‌کند.")
        after = {
            "version": version.number,
            "step": mapped,
            "step_title": step.get("title", mapped),
            "assignee": _person(resolved["assignee"]),
            "target_at": iso(target, workspace),
            "target_text": fa_moment(target, workspace),
        }
    return {
        "before": before,
        "after": after,
        "problems": problems,
        "can_migrate": step is not None
        and not [p for p in problems if p.startswith(("نسخهٔ مقصد", "فقط به", "فرایند همین"))],
    }


def default_fast_path_graph(statuses, require_manager_close=False):
    """Template: ثبت ← رسیدگی ← حل (optionally with a manager close approval)."""
    codes = [row["code"] for row in statuses]

    def pick(*wanted):
        return next((code for code in wanted if code in codes), codes[0] if codes else "")

    steps = [
        {
            "code": "register",
            "title": "ثبت",
            "type": "start",
            "status_code": pick("todo"),
            "assignee": {"type": "subject"},
        },
        {
            "code": "handle",
            "title": "رسیدگی",
            "type": "normal",
            "status_code": pick("in_progress"),
            "assignee": {"type": "subject"},
        },
        {"code": "resolved", "title": "حل", "type": "end", "status_code": pick("done"), "assignee": {"type": "none"}},
    ]
    resolve_to = "resolved"
    if require_manager_close:
        steps.insert(
            2,
            {
                "code": "close_approval",
                "title": "تأیید بستن",
                "type": "approval",
                "status_code": pick("review"),
                "assignee": {"type": "direct_manager"},
            },
        )
        resolve_to = "close_approval"
    transitions = [
        {"code": "contact_resolve", "from": "register", "to": resolve_to, "kind": "end", "label": "حل در تماس اول"},
        {"code": "start_handling", "from": "register", "to": "handle", "kind": "advance", "label": "شروع رسیدگی"},
        {"code": "resolve", "from": "handle", "to": resolve_to, "kind": "end", "label": "حل شد"},
    ]
    if require_manager_close:
        transitions += [
            {
                "code": "close_approve",
                "from": "close_approval",
                "to": "resolved",
                "kind": "approve",
                "label": "تأیید بستن",
            },
            {
                "code": "close_return",
                "from": "close_approval",
                "to": "handle",
                "kind": "return",
                "label": "بازگشت برای رسیدگی",
                "reason_required": True,
            },
        ]
    return {"steps": steps, "transitions": transitions}


def ensure_minutes(value, label):
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError({label: "مدت باید عددی مثبت بر حسب دقیقهٔ کاری باشد."})
    return value
