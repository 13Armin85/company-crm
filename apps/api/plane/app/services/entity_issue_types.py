"""Bridge entity subtypes to Plane IssueType without duplicating native ticket types.

New native types use Plane's external_source/external_id pair as a stable adapter
key. Existing integrated types retain their original external identifiers and
receive a stable metadata code derived from their native id during bootstrap.
Portable imports keep that code and resolve/create the destination IssueType.
"""

from django.db import transaction, ProgrammingError

from plane.db.models import (
    EntityType,
    FieldDefinition,
    FormLayout,
    FormVersion,
    IssueType,
    LookupCategory,
    LookupValue,
)

SOURCE = "crm-entity-engine"
SUPPORT_TICKET_CODE = "ticket-support-solved"
PHONE_TICKET_CODES = ("ticket-phone", "phone-call")
DEFAULT_TICKET_TYPES = (
    ("support-solved", "پشتیبانی نرم افزار"),
    ("bug", "خطای نرم افزار"),
    ("feature", "قابلیت نرم افزار"),
    ("update", "به روز رسانی نرم افزار"),
    ("it-service", "خدمات IT"),
    ("administrative", "اداری"),
    ("other", "سایر"),
    ("phone", "تماس تلفنی"),
)
PHONE_REASON_FIELD = "ticket_phone_reason"
PHONE_START_FIELD = "ticket_phone_started_at"
PHONE_END_FIELD = "ticket_phone_ended_at"
TICKET_DATE_FIELD = "ticket_call_date"
PHONE_DATE_FIELD = "ticket_phone_date"
PHONE_FROM_FIELD = "ticket_phone_from"
PHONE_TO_FIELD = "ticket_phone_to"
PHONE_REASON_CATEGORY = "ticket-phone-reason"
PHONE_REASONS = (
    ("guidance", "راهنمایی"),
    ("follow_up", "پیگیری"),
    ("support", "رفع مشکل"),
)


def ensure_phone_ticket_reason(workspace, subtype):
    """Give phone tickets an administrator-managed required choice."""
    category, _ = LookupCategory.objects.get_or_create(
        workspace=workspace,
        code=PHONE_REASON_CATEGORY,
        defaults={"title": "موضوع تماس تلفنی"},
    )
    for position, (code, title) in enumerate(PHONE_REASONS):
        LookupValue.objects.get_or_create(
            category=category,
            code=code,
            defaults={"title": title, "position": position},
        )
    FieldDefinition.objects.get_or_create(
        workspace=workspace,
        code=PHONE_REASON_FIELD,
        defaults={
            "title": "موضوع تماس تلفنی",
            "kind": "select",
            "config": {"required": True, "lookup_codes": True},
            "lookup": category,
        },
    )
    for code, title in (
        (PHONE_START_FIELD, "شروع تماس"),
        (PHONE_END_FIELD, "پایان تماس"),
    ):
        FieldDefinition.objects.get_or_create(
            workspace=workspace,
            code=code,
            defaults={"title": title, "kind": "datetime", "config": {"required": True}},
        )
    FieldDefinition.objects.get_or_create(
        workspace=workspace,
        code=TICKET_DATE_FIELD,
        defaults={"title": "تاریخ تیکت", "kind": "date", "config": {"default_dynamic": "today"}},
    )
    for code, title, kind in (
        (PHONE_DATE_FIELD, "تاریخ تماس", "date"),
        (PHONE_FROM_FIELD, "از ساعت", "time"),
        (PHONE_TO_FIELD, "تا ساعت", "time"),
    ):
        FieldDefinition.objects.get_or_create(
            workspace=workspace, code=code, defaults={"title": title, "kind": kind, "config": {"required": True}}
        )
    form = FormLayout.objects.get(entity=subtype)
    if form.published_id and form.published.number > 1:
        return
    published_layout = dict(form.published.schema if form.published else {"tabs": [], "sections": []})
    has_modern_times = any(
        binding.get("field") in {PHONE_DATE_FIELD, PHONE_FROM_FIELD, PHONE_TO_FIELD}
        for section in published_layout.get("sections", [])
        for binding in section.get("bindings", [])
    )
    normalize_layout = with_phone_essentials if has_modern_times else _with_phone_reason
    published_layout, changed = normalize_layout(published_layout)
    if not changed:
        return
    form.draft, _ = normalize_layout(dict(form.draft or {"tabs": [], "sections": []}))
    form.published = FormVersion.objects.create(
        layout=form,
        number=(form.versions.order_by("-number").first().number if form.versions.exists() else 0) + 1,
        schema=published_layout,
        change_note="افزودن موضوع تماس تلفنی",
    )
    form.save(update_fields=["draft", "published", "updated_at"])


def _with_phone_reason(layout):
    from copy import deepcopy

    layout = deepcopy(layout)
    sections = list(layout.get("sections") or [])
    removed = False
    for item in sections:
        bindings = item.get("bindings", [])
        item["bindings"] = [
            binding for binding in bindings if binding.get("field") not in {PHONE_START_FIELD, PHONE_END_FIELD}
        ]
        removed = removed or len(bindings) != len(item["bindings"])
    bound = {binding.get("field") for section in sections for binding in section.get("bindings", [])}
    fields = [PHONE_REASON_FIELD, PHONE_DATE_FIELD, PHONE_FROM_FIELD, PHONE_TO_FIELD]
    missing = [field for field in fields if field not in bound]
    if not missing:
        return layout, removed
    section = next((item for item in sections if item.get("id") == "phone_details"), None)
    if section is None:
        section = {"id": "phone_details", "title": "جزئیات تماس تلفنی", "columns": 1, "bindings": []}
        sections.append(section)
    section["bindings"] = [*section.get("bindings", []), *({"field": field, "required": True} for field in missing)]
    return {**layout, "sections": sections}, True


def with_phone_essentials(layout):
    """Keep the interval visible in the same customized form; never append a second form."""
    from copy import deepcopy

    layout = deepcopy(layout)
    fields = [PHONE_DATE_FIELD, PHONE_FROM_FIELD, PHONE_TO_FIELD]
    sections = layout.get("sections", [])
    # Leave malformed drafts to validate_layout's structured validation errors.
    if not isinstance(sections, list) or any(
        not isinstance(section, dict)
        or not isinstance(section.get("bindings"), list)
        or any(not isinstance(binding, dict) for binding in section["bindings"])
        for section in sections
    ):
        return layout, False
    changed = False
    for section in sections:
        for binding in section["bindings"]:
            if binding.get("field") in fields:
                required = {
                    "required": True,
                    "hidden": False,
                    "readonly": False,
                    "visible_if": None,
                    "required_if": None,
                }
                for key, value in required.items():
                    if key in binding or key == "required":
                        if binding.get(key) != value:
                            binding[key] = value
                            changed = True
    bound = {binding.get("field") for section in sections for binding in section.get("bindings", [])}
    missing = [field for field in fields if field not in bound]
    if not missing:
        return layout, changed
    sections = layout.setdefault("sections", [])
    section = next((item for item in sections if item.get("id") == "phone_details"), None)
    if section is None:
        section = {
            "id": "phone_details",
            "title": "زمان تماس تلفنی",
            "columns": layout.get("columns", 1),
            "bindings": [],
        }
        sections.append(section)
    section.setdefault("bindings", []).extend({"field": field, "required": True} for field in missing)
    return layout, True


def phone_interval(values, workspace):
    """One company-local date and two wall times become the existing activity timestamps."""
    from datetime import date, datetime, time
    from rest_framework.exceptions import ValidationError
    from .work_calendar import calendar_zone

    try:
        day = date.fromisoformat(str(values.get(PHONE_DATE_FIELD, "")))
        start = time.fromisoformat(str(values.get(PHONE_FROM_FIELD, "")))
        end = time.fromisoformat(str(values.get(PHONE_TO_FIELD, "")))
    except ValueError:
        raise ValidationError({PHONE_DATE_FIELD: "تاریخ تماس و ساعت شروع و پایان را کامل وارد کنید."})
    if start.tzinfo or end.tzinfo or start.second or end.second or end <= start:
        raise ValidationError({PHONE_TO_FIELD: "ساعت پایان باید بعد از ساعت شروع و در همان تاریخ باشد."})
    zone = calendar_zone(workspace)
    return {
        PHONE_START_FIELD: datetime.combine(day, start, zone).isoformat(),
        PHONE_END_FIELD: datetime.combine(day, end, zone).isoformat(),
    }


def phone_records(workspace, day=None):
    from datetime import timedelta
    from django.db.models import Q
    from plane.db.models import EntityRecord

    rows = EntityRecord.objects.filter(
        workspace=workspace, entity__code="ticket", subtype__code__in=PHONE_TICKET_CODES
    )
    if day is None:
        return rows
    # Offset timestamps may have a different calendar date before conversion.
    dates = (day - timedelta(days=1), day, day + timedelta(days=1))
    timestamps = Q()
    for date in dates:
        timestamps |= Q(data__ticket_phone_started_at__startswith=date.isoformat())
    return rows.filter(
        Q(data__ticket_phone_date=day.isoformat()) | Q(data__ticket_call_date=day.isoformat()) | timestamps
    )


def report_phone_interval(values, workspace, day=None):
    """Project the saved call interval in company time, including both legacy formats."""
    from django.utils.dateparse import parse_datetime
    from rest_framework.exceptions import ValidationError
    from .work_calendar import calendar_zone

    if values.get(PHONE_DATE_FIELD) or not (values.get(PHONE_START_FIELD) and values.get(PHONE_END_FIELD)):
        values = {**values, PHONE_DATE_FIELD: values.get(PHONE_DATE_FIELD) or values.get(TICKET_DATE_FIELD)}
        try:
            values = phone_interval(values, workspace)
        except ValidationError:
            return {}
    try:
        starts, ends = (parse_datetime(str(values[key])) for key in (PHONE_START_FIELD, PHONE_END_FIELD))
    except ValueError:
        return {}
    if not starts or not ends:
        return {}
    zone = calendar_zone(workspace)
    starts, ends = (
        value.astimezone(zone) if value.tzinfo else value.replace(tzinfo=zone)
        for value in (starts, ends)
    )
    if ends <= starts or starts.date() != ends.date() or day is not None and starts.date() != day:
        return {}
    seconds = int(ends.timestamp() - starts.timestamp())
    return {"starts_at": starts.isoformat(), "ends_at": ends.isoformat(), "worked_seconds": seconds}


def phone_intervals(workspace, issue_ids, day=None):
    if not issue_ids:
        return {}
    intervals = {}
    for key, data in phone_records(workspace, day).filter(source_id__in=issue_ids).values_list("source_id", "data"):
        interval = report_phone_interval(data, workspace, day)
        if interval:
            intervals[key] = interval
    return intervals


def ensure_default_ticket_types(workspace):
    """Seed standard ticket choices without changing administrator types."""
    for position, (code, name) in enumerate(DEFAULT_TICKET_TYPES, 1):
        native = IssueType.objects.filter(
            workspace=workspace, external_source=SOURCE, external_id=f"ticket-{code}", deleted_at__isnull=True
        ).first()
        if native is None:
            native = IssueType.objects.filter(workspace=workspace, name=name, deleted_at__isnull=True).first()
        if native is None:
            native = IssueType.objects.create(
                workspace=workspace,
                name=name,
                level=position,
                external_source=SOURCE,
                external_id=f"ticket-{code}",
            )
        subtype = sync_native_subtype(native)
        if code == "support-solved" and subtype and "ticket_type_default" not in subtype.view_settings:
            siblings = EntityType.objects.filter(parent_id=subtype.parent_id)
            if not any(
                "ticket_type_default" in settings for settings in siblings.values_list("view_settings", flat=True)
            ):
                subtype.view_settings = {**subtype.view_settings, "ticket_type_default": True}
                subtype.save(update_fields=["view_settings", "updated_at"])
        if code == "phone" and subtype:
            ensure_phone_ticket_reason(workspace, subtype)


def native_type_for_subtype(subtype, create=True):
    if not subtype or not subtype.parent_id or subtype.parent.adapter != "ticket":
        return None
    native = IssueType.objects.filter(
        workspace=subtype.workspace, external_source=SOURCE, external_id=subtype.code
    ).first()
    if not native and subtype.code.startswith("issue-type-"):
        from uuid import UUID

        try:
            identifier = UUID(subtype.code.removeprefix("issue-type-"))
        except ValueError:
            identifier = None
        if identifier:
            native = IssueType.objects.filter(workspace=subtype.workspace, id=identifier).first()
    if not native and create:
        native = IssueType.objects.create(
            workspace=subtype.workspace,
            name=subtype.title,
            description=subtype.description,
            is_active=subtype.is_active,
            external_source=SOURCE,
            external_id=subtype.code,
        )
    return native


@transaction.atomic
def sync_native_subtype(native):
    try:
        with transaction.atomic():
            root = EntityType.objects.filter(workspace=native.workspace, adapter="ticket", parent__isnull=True).first()
    except ProgrammingError as exc:
        if getattr(exc.__cause__, "sqlstate", None) == "42P01":
            return None
        raise
    if not root:
        return None
    code = native.external_id if native.external_source == SOURCE else f"issue-type-{native.id}"
    subtype, created = EntityType.objects.get_or_create(
        workspace=native.workspace,
        code=code,
        defaults={
            "parent": root,
            "title": native.name,
            "description": native.description,
            "is_active": native.is_active and native.deleted_at is None,
            "title_field": root.title_field,
            "record_permissions": root.record_permissions,
        },
    )
    expected = {
        "title": native.name,
        "description": native.description,
        "is_active": native.is_active and native.deleted_at is None,
    }
    if not created and any(getattr(subtype, key) != value for key, value in expected.items()):
        EntityType.objects.filter(id=subtype.id).update(**expected)
        for key, value in expected.items():
            setattr(subtype, key, value)
    layout = {"tabs": [], "sections": []}
    form, new_form = FormLayout.objects.get_or_create(entity=subtype, defaults={"draft": layout})
    if new_form:
        form.published = FormVersion.objects.create(
            layout=form, number=1, schema=layout, change_note="اتصال نوع تیکت موجود"
        )
        form.save(update_fields=["published", "updated_at"])
    return subtype
