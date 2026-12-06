"""Bounded, permission-scoped option lists and column filters for the work table."""
import json
from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db.models import Case, CharField, Exists, F, OuterRef, Q, Value, When
from django.db.models.functions import Cast, Coalesce, Concat, TruncDate
from rest_framework.exceptions import PermissionDenied, ValidationError

from plane.db.models import EntityType, IssueAssignee, User
from plane.utils.work_statuses import WORK_STATUSES

FIELDS = {"title", "reference", "project", "status", "priority", "deadline", "assignee", "creator", "created"}
EMPTY = "__empty__"
LABELS = {code: title for code, title, _ in WORK_STATUSES}
TERMINAL_CODES = {"done", "test_passed", "duplicate", "impossible", "closed"}
TERMINAL_NAMES = [LABELS[code] for code in TERMINAL_CODES] + ["Done", "Closed", "Duplicate", "Impossible", "Test Passed"]


def closed_work_q():
    return Q(project__isnull=True, status__in=TERMINAL_CODES) | Q(project__isnull=False, state__name__in=TERMINAL_NAMES)


def ensure_column_access(user, workspace, requested):
    """Option lists must not reveal a field hidden by the record field policy."""
    if not requested:
        return
    from .entity_schema import can_field, role_ids, schema_fields
    entity = EntityType.objects.filter(workspace__slug=workspace, code="ticket", parent__isnull=True).select_related("workspace").first()
    if not entity:
        return
    roles = role_ids(user, entity.workspace)
    if getattr(roles, "administrator", False):
        return
    sources = {
        "title": {"name"}, "reference": {"sequence_id"}, "project": {"project_id"},
        "status": {"status", "state_id", "work_status"}, "priority": {"priority"},
        "deadline": {"target_minutes", "target_date"}, "assignee": {"assignee_id", "assignee_ids"},
        "creator": {"created_by_id"}, "created": {"created_at"},
    }
    guarded_sources = set().union(*(sources.get(field, set()) for field in requested))
    _, definitions = schema_fields(entity)
    if any(field.get("binding", {}).get("source") in guarded_sources and
           (not can_field(field, roles) or field.get("config", {}).get("secret")) for field in definitions.values()):
        raise PermissionDenied("مجوز مشاهدهٔ گزینه‌های این ستون را ندارید.")


def parse_filters(request):
    raw = request.query_params.get("column_filters", "{}")
    try:
        if len(raw) > 16000:
            raise ValueError()
        values = json.loads(raw)
        if not isinstance(values, dict) or set(values) - FIELDS:
            raise ValueError()
        for field, selected in values.items():
            if not isinstance(selected, list) or len(selected) > 100 or any(not isinstance(v, str) or len(v) > 200 for v in selected):
                raise ValueError()
        return {field: list(dict.fromkeys(selected)) for field, selected in values.items() if selected}
    except (ValueError, TypeError):
        raise ValidationError({"column_filters": "فیلتر ستون‌ها معتبر نیست."})


def _uuids(values):
    try:
        return [UUID(value) for value in values]
    except (ValueError, TypeError, AttributeError):
        raise ValidationError({"column_filters": "شناسهٔ فیلتر ستون معتبر نیست."})


def apply_filters(rows, filters, exclude=None):
    for field, values in filters.items():
        if field == exclude:
            continue
        named = [v for v in values if v != EMPTY]
        if field in {"title", "reference"}:
            rows = rows.filter(id__in=_uuids(values))
        elif field == "project":
            rows = rows.filter(Q(project_id__in=_uuids(named)) | (Q(project__isnull=True) if EMPTY in values else Q(pk__in=[])))
        elif field == "creator":
            rows = rows.filter(Q(created_by_id__in=_uuids(named)) | (Q(created_by__isnull=True) if EMPTY in values else Q(pk__in=[])))
        elif field == "assignee":
            assignments = IssueAssignee.objects.filter(issue_id=OuterRef("pk"))
            selected = assignments.filter(assignee_id__in=_uuids(named))
            rows = rows.filter(Q(Exists(selected)) | Q(assignee_id__in=_uuids(named)) | (~Q(Exists(assignments)) & Q(assignee__isnull=True) if EMPTY in values else Q(pk__in=[])))
        elif field == "status":
            states = [v[2:] for v in values if v.startswith("p:")]
            standalone = [v[2:] for v in values if v.startswith("s:")]
            if len(states) + len(standalone) != len(values) or set(standalone) - set(LABELS):
                raise ValidationError({"column_filters": "وضعیت انتخاب‌شده معتبر نیست."})
            rows = rows.filter(Q(project__isnull=True, status__in=standalone) | Q(project__isnull=False, state_id__in=_uuids(states)))
        elif field == "priority":
            rows = rows.filter(priority__in=values)
        elif field == "deadline":
            try:
                minutes = [int(value) for value in named]
                if any(value < 0 or value > 525600 for value in minutes):
                    raise ValueError()
            except ValueError:
                raise ValidationError({"column_filters": "مدت انتخاب‌شده معتبر نیست."})
            rows = rows.filter(Q(target_minutes__in=minutes) | (Q(target_minutes__isnull=True) if EMPTY in values else Q(pk__in=[])))
        elif field == "created":
            try:
                dates = [date.fromisoformat(value) for value in values]
            except ValueError:
                raise ValidationError({"column_filters": "تاریخ انتخاب‌شده معتبر نیست."})
            rows = rows.annotate(_created_day=TruncDate("created_at", tzinfo=ZoneInfo("Asia/Tehran"))).filter(_created_day__in=dates)
    return rows.distinct()


def column_options(rows, field, request):
    if field not in FIELDS:
        raise ValidationError({"options_for": "این ستون فیلتر ندارد."})
    cast = lambda name: Cast(name, output_field=CharField())
    identifier = cast("id")
    label = F("name")
    if field == "reference":
        label = Concat(Coalesce("project__identifier", Value("TEAM")), Value("-"), cast("sequence_id"))
    elif field == "project":
        identifier, label = Coalesce(cast("project_id"), Value(EMPTY)), Coalesce("project__name", Value("بدون پروژه"))
    elif field == "status":
        identifier = Case(When(project__isnull=True, then=Concat(Value("s:"), F("status"))), default=Concat(Value("p:"), cast("state_id")), output_field=CharField())
        label = Case(When(project__isnull=True, then=Case(*[When(status=code, then=Value(title)) for code, title in LABELS.items()], default=F("status"))), default=Coalesce("state__name", Value("بدون وضعیت")), output_field=CharField())
    elif field == "priority":
        identifier = F("priority")
        label = Case(*[When(priority=code, then=Value(title)) for code, title in {"urgent": "فوری", "high": "زیاد", "medium": "متوسط", "low": "کم", "none": "بدون اولویت"}.items()], default=F("priority"), output_field=CharField())
    elif field == "deadline":
        identifier = Coalesce(cast("target_minutes"), Value(EMPTY))
        label = Coalesce(cast("target_minutes"), Value("بدون مهلت"))
    elif field == "creator":
        identifier, label = Coalesce(cast("created_by_id"), Value(EMPTY)), Coalesce("created_by__display_name", Value("نامشخص"))
    elif field == "created":
        identifier = Cast(TruncDate("created_at", tzinfo=ZoneInfo("Asia/Tehran")), output_field=CharField())
        label = identifier
    if field == "assignee":
        assigned = IssueAssignee.objects.filter(issue_id__in=rows.values("id"))
        people = User.objects.filter(Q(id__in=assigned.values("assignee_id")) | Q(id__in=rows.values("assignee_id")))
        options = people.annotate(_option_id=cast("id"), _option_label=F("display_name")).values("_option_id", "_option_label").order_by()
        empty = rows.filter(assignee__isnull=True).filter(~Exists(IssueAssignee.objects.filter(issue_id=OuterRef("pk")))).annotate(_option_id=Value(EMPTY, output_field=CharField()), _option_label=Value("بدون مسئول", output_field=CharField())).values("_option_id", "_option_label").order_by()
        options = options.union(empty)
    else:
        options = rows.annotate(_option_id=identifier, _option_label=label).values("_option_id", "_option_label").order_by().distinct()
    term = request.query_params.get("options_q", "").strip()[:100]
    # UNION cannot be filtered in Django: restrict its source branches instead.
    if term and field == "assignee":
        options = people.filter(display_name__icontains=term).annotate(_option_id=cast("id"), _option_label=F("display_name")).values("_option_id", "_option_label").order_by().union(empty if term in "بدون مسئول" else empty.none())
    elif term:
        options = options.filter(_option_label__icontains=term)
    try:
        page = int(request.query_params.get("options_page", 1))
        if not 1 <= page <= 100000:
            raise ValueError()
    except ValueError:
        raise ValidationError({"options_page": "صفحهٔ گزینه‌ها معتبر نیست."})
    size = 100
    values = list(options.order_by("_option_label", "_option_id")[(page - 1) * size:page * size + 1])
    return {"options": [{"id": str(row["_option_id"]), "label": str(row["_option_label"])} for row in values[:size]], "more": len(values) > size, "page": page}
