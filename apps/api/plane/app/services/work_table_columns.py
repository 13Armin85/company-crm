"""Bounded, permission-scoped option lists and column filters for the work table."""

import json
import re
from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import Case, CharField, Exists, F, Func, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Cast, Coalesce, Concat, TruncDate
from rest_framework.exceptions import PermissionDenied, ValidationError

from plane.db.models import (
    EntityType,
    IssueAssignee,
    LookupValue,
    OrganizationRole,
    OrganizationUnit,
    User,
    WorkspaceMember,
)
from plane.utils.work_statuses import WORK_STATUSES
from .user_labels import user_label_expression

FIELDS = {
    "title",
    "reference",
    "project",
    "ticket_type",
    "ticket_date",
    "status",
    "priority",
    "deadline",
    "assignee",
    "creator",
    "created",
    "end",
}
EMPTY = "__empty__"
LABELS = {code: title for code, title, _ in WORK_STATUSES}
TERMINAL_CODES = {code for code, _, group in WORK_STATUSES if group in {"completed", "cancelled"}}


def closed_work_q():
    return Q(project__isnull=True, status__in=TERMINAL_CODES) | Q(
        project__isnull=False, state__group__in=["completed", "cancelled"]
    )


def engine_field(field):
    return isinstance(field, str) and re.fullmatch(r"engine:[a-zA-Z0-9_-]{1,120}", field) is not None


def engine_column(rows, field, request, workspace):
    """Reuse the entity query's field, relation and conditional-read policies."""
    from django.contrib.postgres.expressions import ArraySubquery
    from .entity_query import EntityQuery
    from .entity_query_expressions import ToJSON

    entity = EntityType.objects.get(workspace__slug=workspace, code="ticket", parent__isnull=True)
    query = EntityQuery(entity, request.user, request)
    code = field.removeprefix("engine:")
    definition = query.describe(code, "filterable")
    query.rows = query.rows.filter(source_id__in=rows.values("id"))
    value = query.display(code) if definition["kind"] == "relation" else query.scalar(code)
    label = Cast(F(value), output_field=CharField())
    if definition["kind"] == "relation":
        from .table_reference_labels import relation_label_rows
        from .entity_query_expressions import RelationMatch
        from django.db.models.fields.json import KeyTextTransform

        scope = relation_label_rows(entity.workspace, request.user, definition, request)
        if scope is None:
            label = Value("بدون مقدار", output_field=CharField())
        else:
            target, title_field, references = scope
            references = references.annotate(_reference=ToJSON(OuterRef(value))).filter(
                RelationMatch(F("id"), F("_reference"), bool(definition["config"].get("multiple")))
            )
            source = title_field.get("binding", {}).get("source")
            title = (
                Cast(F(source), CharField())
                if target.adapter and source
                else Coalesce(KeyTextTransform(target.title_field, "data"), F("number"), output_field=CharField())
            )
            references = references.annotate(_reference_title=title)
            label = Cast(
                ToJSON(ArraySubquery(references.order_by("id").values("_reference_title"))), output_field=CharField()
            )
    elif definition.get("lookup"):
        lookup = LookupValue.objects.filter(category__workspace=entity.workspace, category__code=definition["lookup"])
        lookup = lookup.annotate(
            _key=F("code") if definition["config"].get("lookup_codes") else Cast("id", CharField())
        )
        label = Subquery(lookup.filter(_key=OuterRef(value)).values("title")[:1])
    elif definition["kind"] in {"user", "role", "unit"}:
        from .entity_query_expressions import RelationMatch

        kind = definition["kind"]
        if kind == "user":
            people = WorkspaceMember.all_objects.filter(workspace=entity.workspace).values("member_id")
            references = User.objects.filter(pk__in=people).annotate(_choice_title=user_label_expression())
        else:
            model = OrganizationRole if kind == "role" else OrganizationUnit
            references = model.all_objects.filter(workspace=entity.workspace).annotate(
                _choice_title=F("name" if kind == "role" else "title"),
            )
        references = references.annotate(
            _matches=RelationMatch(
                F("id"),
                ToJSON(OuterRef(value)),
                bool(definition["config"].get("multiple")),
            )
        ).filter(_matches=True)
        label = Cast(ToJSON(ArraySubquery(references.order_by("id").values("_choice_title"))), output_field=CharField())
    options = query.rows.annotate(
        _option_id=Func(
            Coalesce(Cast(ToJSON(F(value)), CharField()), Value("null")),
            template="encode(sha256(convert_to(%(expressions)s, 'UTF8')), 'hex')",
            output_field=CharField(),
        ),
        _option_label=Coalesce(label, Value("بدون مقدار"), output_field=CharField()),
    )
    return options


def ensure_column_access(user, workspace, requested):
    """Option lists must not reveal a field hidden by the record field policy."""
    if not requested:
        return
    from .entity_schema import can_field, role_ids, schema_fields, is_ticket_recipient_alias

    entity = (
        EntityType.objects.filter(workspace__slug=workspace, code="ticket", parent__isnull=True)
        .select_related("workspace")
        .first()
    )
    if not entity:
        return
    roles = role_ids(user, entity.workspace)
    if getattr(roles, "administrator", False):
        return
    sources = {
        "title": {"name"},
        "reference": {"sequence_id"},
        "project": {"project_id"},
        "ticket_type": {"type_id"},
        "status": {"status", "state_id", "work_status"},
        "priority": {"priority"},
        "deadline": {"target_minutes", "target_date"},
        "assignee": {"assignee_id", "assignee_ids"},
        "creator": {"created_by_id"},
        "created": {"created_at"},
        "end": {"target_minutes", "target_date"},
    }
    guarded_sources = set().union(*(sources.get(field, set()) for field in requested))
    _, definitions = schema_fields(entity)
    if any(
        (
            field.get("binding", {}).get("source") in guarded_sources
            or "assignee" in requested
            and is_ticket_recipient_alias(entity, field)
            or f"engine:{field['code']}" in requested
        )
        and (not can_field(field, roles) or field.get("config", {}).get("secret"))
        for field in definitions.values()
    ):
        raise PermissionDenied("مجوز مشاهدهٔ گزینه‌های این ستون را ندارید.")


def parse_filters(request):
    raw = request.query_params.get("column_filters", "{}")
    try:
        if len(raw) > 16000:
            raise ValueError()
        values = json.loads(raw)
        if not isinstance(values, dict) or any(field not in FIELDS and not engine_field(field) for field in values):
            raise ValueError()
        for field, selected in values.items():
            if (
                not isinstance(selected, list)
                or len(selected) > 100
                or any(not isinstance(v, str) or len(v) > 200 for v in selected)
            ):
                raise ValueError()
        return {field: list(dict.fromkeys(selected)) for field, selected in values.items() if selected}
    except (ValueError, TypeError):
        raise ValidationError({"column_filters": "فیلتر ستون‌ها معتبر نیست."})


def _uuids(values):
    try:
        return [UUID(value) for value in values]
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({"column_filters": "شناسهٔ فیلتر ستون معتبر نیست."})


def ticket_date_search(raw):
    """Match ISO or the same Solar Hijri date rendered in the table."""
    from datetime import timedelta
    from .entity_view_export import jalali

    digits = raw.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")).replace("/", "-")
    if not re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", digits):
        return None
    year, month, day = map(int, digits.split("-"))
    try:
        if year >= 1700:
            return date(year, month, day).isoformat()
        if 1200 <= year and 1 <= month <= 12 and 1 <= day <= 31:
            offset = 31 * (month - 1) - max(month - 7, 0) + day - 1
            for march in (20, 21, 22):
                candidate = date(year + 621, 3, march) + timedelta(days=offset)
                if jalali(candidate) == f"{year:04}/{month:02}/{day:02}":
                    return candidate.isoformat()
    except ValueError:
        return None
    return None


def phone_tickets(workspace):
    from plane.db.models import EntityRecord

    return EntityRecord.objects.filter(
        workspace__slug=workspace, entity__code="ticket", subtype__code__in=["ticket-phone", "phone-call"]
    )


def apply_filters(rows, filters, exclude=None, request=None, workspace=None):
    for field, values in filters.items():
        if field == exclude:
            continue
        named = [v for v in values if v != EMPTY]
        if engine_field(field):
            if any(not re.fullmatch(r"[0-9a-f]{64}", value) for value in values):
                raise ValidationError({"column_filters": "گزینهٔ ستون معتبر نیست."})
            options = engine_column(rows, field, request, workspace)
            rows = rows.filter(id__in=options.filter(_option_id__in=values).values("source_id"))
        elif field in {"title", "reference"}:
            rows = rows.filter(id__in=_uuids(values))
        elif field == "project":
            rows = rows.filter(
                Q(project_id__in=_uuids(named)) | (Q(project__isnull=True) if EMPTY in values else Q(pk__in=[]))
            )
        elif field == "ticket_date":
            dates = phone_tickets(workspace)
            condition = Q(data__ticket_call_date__in=named)
            if EMPTY in values:
                condition |= ~Q(data__has_key="ticket_call_date") | Q(data__ticket_call_date=None)
            rows = rows.filter(pk__in=dates.filter(condition).values("source_id"))
        elif field == "ticket_type":
            rows = rows.filter(
                Q(type_id__in=_uuids(named)) | (Q(type__isnull=True) if EMPTY in values else Q(pk__in=[]))
            )
        elif field == "creator":
            rows = rows.filter(
                Q(created_by_id__in=_uuids(named)) | (Q(created_by__isnull=True) if EMPTY in values else Q(pk__in=[]))
            )
        elif field == "assignee":
            assignments = IssueAssignee.objects.filter(issue_id=OuterRef("pk"))
            selected = assignments.filter(assignee_id__in=_uuids(named))
            rows = rows.filter(
                Q(Exists(selected))
                | Q(assignee_id__in=_uuids(named))
                | (~Q(Exists(assignments)) & Q(assignee__isnull=True) if EMPTY in values else Q(pk__in=[]))
            )
        elif field == "status":
            states = [v[2:] for v in values if v.startswith("p:")]
            standalone = [v[2:] for v in values if v.startswith("s:")]
            canonical = [v[2:] for v in values if v.startswith("c:")]
            if len(states) + len(standalone) + len(canonical) != len(values) or (
                set(standalone) | set(canonical)
            ) - set(LABELS):
                raise ValidationError({"column_filters": "وضعیت انتخاب‌شده معتبر نیست."})
            rows = rows.filter(
                Q(project__isnull=True, status__in=standalone + canonical)
                | Q(project__isnull=False, state_id__in=_uuids(states))
                | Q(project__isnull=False, state__semantic_code__in=canonical)
            )
        elif field == "priority":
            rows = rows.filter(priority__in=values)
        elif field == "deadline":
            try:
                minutes = [int(value) for value in named]
                if any(value < 0 or value > 525600 for value in minutes):
                    raise ValueError()
            except ValueError:
                raise ValidationError({"column_filters": "مدت انتخاب‌شده معتبر نیست."})
            rows = rows.filter(
                Q(target_minutes__in=minutes) | (Q(target_minutes__isnull=True) if EMPTY in values else Q(pk__in=[]))
            )
        elif field in {"created", "end"}:
            try:
                dates = [date.fromisoformat(value) for value in named]
            except ValueError:
                raise ValidationError({"column_filters": "تاریخ انتخاب‌شده معتبر نیست."})
            if field == "end":
                query = Q(target_started_at__isnull=False, target_at__isnull=False, _end_day__in=dates)
                if EMPTY in values:
                    query |= Q(target_started_at__isnull=True) | Q(target_at__isnull=True)
                rows = rows.annotate(_end_day=TruncDate("target_at", tzinfo=ZoneInfo("Asia/Tehran"))).filter(query)
            else:
                rows = rows.annotate(_created_day=TruncDate("created_at", tzinfo=ZoneInfo("Asia/Tehran"))).filter(
                    _created_day__in=dates
                )
    return rows.distinct()


def column_options(rows, field, request, workspace=None):
    if field not in FIELDS and not engine_field(field):
        raise ValidationError({"options_for": "این ستون فیلتر ندارد."})
    if field == "ticket_date":
        from .entity_view_export import jalali

        dates = phone_tickets(workspace).filter(source_id__in=rows.values("pk")).order_by()
        term = request.query_params.get("options_q", "").strip()[:100]
        options = []
        for value in dates.values_list("data__ticket_call_date", flat=True).distinct():
            label = jalali(date.fromisoformat(value)) if value else "تاریخ ثبت نشده"
            if term in label or term in (value or ""):
                options.append({"id": value or EMPTY, "label": label})
        options.sort(key=lambda option: option["id"], reverse=True)
        try:
            page = int(request.query_params.get("options_page", 1))
            if not 1 <= page <= 100000:
                raise ValueError()
        except ValueError:
            raise ValidationError({"options_page": "شماره صفحه معتبر نیست."})
        return {"options": options[(page - 1) * 100:page * 100], "more": len(options) > page * 100, "page": page}
    if field == "status":
        # A status is a catalog choice, independent of rows, active tab or page.
        term = request.query_params.get("options_q", "").strip()[:100]
        try:
            page = int(request.query_params.get("options_page", 1))
            if not 1 <= page <= 100000:
                raise ValueError()
        except ValueError:
            raise ValidationError({"options_page": "صفحهٔ گزینه‌ها معتبر نیست."})
        options = [
            {"id": f"c:{code}", "label": title}
            for code, title, _ in WORK_STATUSES
            if not term or term.casefold() in title.casefold()
        ]
        return {"options": options if page == 1 else [], "more": False, "page": page}
    cast = lambda name: Cast(name, output_field=CharField())
    identifier = cast("id")
    label = F("name")
    if field == "reference":
        label = Concat(Coalesce("project__identifier", Value("TEAM")), Value("-"), cast("sequence_id"))
    elif field == "project":
        identifier, label = Coalesce(cast("project_id"), Value(EMPTY)), Coalesce("project__name", Value("بدون پروژه"))
    elif field == "ticket_type":
        identifier, label = Coalesce(cast("type_id"), Value(EMPTY)), Coalesce("type__name", Value("بدون دسته‌بندی"))
    elif field == "status":
        identifier = Case(
            When(project__isnull=True, then=Concat(Value("s:"), F("status"))),
            default=Concat(Value("p:"), cast("state_id")),
            output_field=CharField(),
        )
        label = Case(
            When(
                project__isnull=True,
                then=Case(
                    *[When(status=code, then=Value(title)) for code, title in LABELS.items()], default=F("status")
                ),
            ),
            default=Coalesce("state__name", Value("بدون وضعیت")),
            output_field=CharField(),
        )
    elif field == "priority":
        identifier = F("priority")
        label = Case(
            *[
                When(priority=code, then=Value(title))
                for code, title in {
                    "urgent": "فوری",
                    "high": "زیاد",
                    "medium": "متوسط",
                    "low": "کم",
                    "none": "بدون اولویت",
                }.items()
            ],
            default=F("priority"),
            output_field=CharField(),
        )
    elif field == "deadline":
        identifier = Coalesce(cast("target_minutes"), Value(EMPTY))
        label = Coalesce(cast("target_minutes"), Value("بدون مهلت"))
    elif field == "creator":
        identifier, label = Coalesce(cast("created_by_id"), Value(EMPTY)), user_label_expression("created_by__")
    elif field == "created":
        identifier = Cast(TruncDate("created_at", tzinfo=ZoneInfo("Asia/Tehran")), output_field=CharField())
        label = identifier
    elif field == "end":
        started = Q(target_started_at__isnull=False, target_at__isnull=False)
        day = Cast(TruncDate("target_at", tzinfo=ZoneInfo("Asia/Tehran")), output_field=CharField())
        identifier = Case(When(started, then=day), default=Value(EMPTY), output_field=CharField())
        label = Case(When(started, then=day), default=Value("بدون تاریخ پایان"), output_field=CharField())
    if engine_field(field):
        options = (
            engine_column(rows, field, request, workspace).values("_option_id", "_option_label").order_by().distinct()
        )
    elif field == "assignee":
        assigned = IssueAssignee.objects.filter(issue_id__in=rows.values("id"))
        people = User.objects.filter(Q(id__in=assigned.values("assignee_id")) | Q(id__in=rows.values("assignee_id")))
        options = (
            people.annotate(_option_id=cast("id"), _option_label=user_label_expression())
            .values("_option_id", "_option_label")
            .order_by()
        )
        empty = (
            rows.filter(assignee__isnull=True)
            .filter(~Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk"))))
            .annotate(
                _option_id=Value(EMPTY, output_field=CharField()),
                _option_label=Value("بدون مسئول", output_field=CharField()),
            )
            .values("_option_id", "_option_label")
            .order_by()
        )
        options = options.union(empty)
    else:
        options = (
            rows.annotate(_option_id=identifier, _option_label=label)
            .values("_option_id", "_option_label")
            .order_by()
            .distinct()
        )
    term = request.query_params.get("options_q", "").strip()[:100]
    # UNION cannot be filtered in Django: restrict its source branches instead.
    if term and field == "assignee":
        options = (
            people.annotate(_option_id=cast("id"), _option_label=user_label_expression())
            .filter(_option_label__icontains=term)
            .values("_option_id", "_option_label")
            .order_by()
            .union(empty if term in "بدون مسئول" else empty.none())
        )
    elif term:
        options = options.filter(_option_label__icontains=term)
    try:
        page = int(request.query_params.get("options_page", 1))
        if not 1 <= page <= 100000:
            raise ValueError()
    except ValueError:
        raise ValidationError({"options_page": "صفحهٔ گزینه‌ها معتبر نیست."})
    size = 100
    values = list(options.order_by("_option_label", "_option_id")[(page - 1) * size : page * size + 1])

    def option(row):
        label = str(row["_option_label"])
        if engine_field(field) and label.startswith("["):
            try:
                parts = json.loads(label)
                if isinstance(parts, list):
                    label = "، ".join(str(part) for part in parts) or "بدون مقدار"
            except ValueError:
                pass
        return {"id": str(row["_option_id"]), "label": label}

    return {"options": [option(row) for row in values[:size]], "more": len(values) > size, "page": page}
