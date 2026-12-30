"""Export the complete, permission-scoped work table independently of UI pagination."""
import csv
import json
import re
from datetime import date, datetime, timedelta
from decimal import Decimal
from html import unescape
from io import TextIOWrapper
from itertools import islice
from tempfile import SpooledTemporaryFile
from types import SimpleNamespace
from uuid import UUID
from zoneinfo import ZoneInfo

from django.http import FileResponse
from django.utils import timezone
from django.utils.html import strip_tags
from rest_framework.exceptions import ValidationError

from plane.db.models import EntityType, Issue, LookupValue, Workspace
from plane.utils.csv_utils import sanitize_csv_row
from plane.utils.work_statuses import WORK_STATUSES
from .entity_query import EntityQuery
from .entity_schema import schema_fields
from .entity_view_export import export_cell, flatten, jalali, value_labels
from .surface_config import surface_schema
from .work_table_columns import ensure_column_access
from .work_table_values import work_table_values

NATIVE = {
    "native:عنوان کار": "title", "native:شناسه": "reference", "native:پروژه": "project",
    "native:دسته‌بندی تیکت": "ticket_type", "native:تاریخ تیکت": "ticket_date",
    "native:وضعیت": "status", "native:اولویت": "priority", "native:مهلت انجام": "deadline",
    "native:زمان انجام": "work_time", "native:تاریخ پایان تیکت": "end", "native:تاریخ ایجاد تیکت": "created",
    "native:مسئول": "assignee", "native:ایجادکنندهٔ تیکت": "creator",
}
PRIORITY = {"urgent": "فوری", "high": "زیاد", "medium": "متوسط", "low": "کم", "none": "بدون اولویت"}


def export_columns(request, workspace):
    try:
        columns = json.loads(request.query_params.get("export_columns", "[]"))
    except (ValueError, TypeError):
        raise ValidationError("ستون‌های خروجی معتبر نیستند.")
    if not isinstance(columns, list) or not 1 <= len(columns) <= 80:
        raise ValidationError("برای خروجی یک تا ۸۰ ستون انتخاب کنید.")
    available = surface_schema(workspace, "task" if request.query_params.get("view") == "mine" else "ticket", request.user, request)
    fields = {f"{'engine' if field.get('options_surface') else 'field'}:{field['code']}": field for field in available["table_fields"]}
    seen = set()
    for column in columns:
        if not isinstance(column, dict) or set(column) != {"field", "title"}:
            raise ValidationError("مشخصات ستون‌های خروجی معتبر نیستند.")
        field, title = column["field"], column["title"]
        if not isinstance(field, str) or field in seen or field not in NATIVE and field not in fields:
            raise ValidationError("ستون خروجی ناشناخته یا تکراری است.")
        if not isinstance(title, str) or not title.strip() or len(title) > 255 or any(c in title for c in "\r\n\x00"):
            raise ValidationError("عنوان ستون خروجی معتبر نیست.")
        seen.add(field)
    ensure_column_access(request.user, workspace.slug, {NATIVE.get(field, field) for field in seen})
    return columns, fields


def moment(value):
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None


def date_text(value):
    if not value:
        return ""
    value = moment(value) if isinstance(value, str) else value
    value = timezone.localtime(value, ZoneInfo("Asia/Tehran"))
    return jalali(value.date()) + " " + value.strftime("%H:%M:%S")


def person(value):
    value = value or {}
    return value.get("display_name") or " ".join(filter(None, (value.get("first_name"), value.get("last_name")))) or value.get("username") or value.get("email") or "نامشخص"


def native_values(row, now, statuses, priorities):
    item, deadline = row["item"], row.get("deadline") or {}
    project = item.get("project_detail") or {}
    assignees = item.get("assignee_details") or ([item["assignee_detail"]] if item.get("assignee_detail") else [])
    started = moment(deadline.get("started_at"))
    end = moment(deadline.get("target_at")) if started else None
    if started and not end and deadline.get("target_minutes"):
        end = started + timedelta(minutes=deadline["target_minutes"])
    target, stopped = moment(deadline.get("clock_target")), moment(deadline.get("stopped_at"))
    clock_started = moment(deadline.get("clock_started_at")) or started
    if target or started:
        seconds = int(((target - (stopped or now)) if target else ((stopped or now) - clock_started)).total_seconds() // 1)
        absolute = abs(seconds)
        duration = f"{'−' if seconds < 0 else ''}{absolute // 86400}:{absolute // 3600 % 24:02}:{absolute // 60 % 60:02}:{absolute % 60:02}"
    elif deadline.get("target_minutes"):
        days = Decimal(str(deadline["target_minutes"])) / 1440
        duration = f"{days.normalize():f} روز · پس از شروع"
    else:
        duration = "تعیین نشده"
    work_clock = deadline.get("work_clock")
    work_time = ""
    if work_clock:
        seconds = work_clock["seconds"]
        work_time = f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"
    state = item.get("state_detail") or {}
    code = str(item.get("status") or "")
    return {
        "title": item.get("name", ""),
        "reference": item.get("work_number") or f"{project.get('identifier', 'TEAM')}-{item.get('sequence_id', '')}",
        "project": (project or item.get("project_context") or {}).get("name", "خارج از پروژه"),
        "ticket_date": jalali(date.fromisoformat(item["ticket_date"])) if item.get("ticket_date") else (
            "تاریخ ثبت نشده" if "ticket_date" in item else ""
        ),
        "ticket_type": (item.get("ticket_type") or {}).get("title", "بدون دسته‌بندی"),
        "status": state.get("name") or statuses.get({"Todo": "todo", "In Progress": "in_progress", "Review": "review", "Done": "done", "Blocked": "blocked"}.get(code, code), code),
        "priority": priorities.get(item.get("priority"), item.get("priority") or "بدون اولویت"),
        "deadline": duration, "work_time": work_time, "end": date_text(end) if end else "پس از شروع و تعیین مهلت",
        "created": date_text(item.get("created_at")),
        "assignee": "، ".join(person(value) for value in assignees) or "بدون مسئول",
        "creator": person(item.get("created_by_detail")),
    }


def custom_values(request, entity, identifiers, fields):
    if not fields or not entity:
        return {}
    codes = list(dict.fromkeys(field.split(":", 1)[1] for field in fields))
    native = list(Issue.objects.filter(id__in=identifiers).select_related("project", "state", "created_by"))
    values = work_table_values(entity, request.user, native, codes, request)
    query = EntityQuery(entity, request.user, request)
    definitions = {key.split(":", 1)[1]: definition for key, definition in fields.items()}
    adapter = SimpleNamespace(entity=entity, user=request.user, request=request, describe=lambda code: definitions[code], child=query.child, time_zone=query.time_zone)
    labels = value_labels(adapter, [{"values": row} for row in values.values()])
    result = {}
    for identifier, row in values.items():
        cells = {}
        for key, definition in fields.items():
            code = key.split(":", 1)[1]
            value = row.get(code)
            if definition.get("lookup") or definition["kind"] in {"user", "unit", "role", "relation", "file"}:
                for stored in flatten(value):
                    labels.setdefault(code, {}).setdefault(str(stored), {"title": "انتخاب ثبت‌شده"})
            if definition["kind"] == "rich_text" and value is not None:
                value = unescape(strip_tags(re.sub(r"</(?:p|div)>|<br\s*/?>", "\n", str(value), flags=re.I))).strip()
            cells[key] = export_cell(adapter, code, value, labels)
        result[identifier] = cells
    return result


def work_table_csv(request, slug, rows, serialize):
    workspace = Workspace.objects.get(slug=slug)
    columns, available_fields = export_columns(request, workspace)
    fields = {column["field"]: available_fields[column["field"]] for column in columns if column["field"] not in NATIVE}
    entity = EntityType.objects.filter(workspace=workspace, code="ticket", parent__isnull=True).first()
    statuses = {code: title for code, title, _ in WORK_STATUSES}
    statuses.update(dict(LookupValue.objects.filter(category__workspace=workspace, category__code="task-status").values_list("code", "title")))
    priorities = dict(PRIORITY)
    if entity:
        _, definitions = schema_fields(entity)
        priority = next((field for field in definitions.values() if field["binding"].get("source") == "priority" and field.get("lookup")), None)
        if priority:
            priorities.update(dict(LookupValue.objects.filter(category__workspace=workspace, category__code=priority["lookup"]).values_list("code", "title")))
    try:
        selected = json.loads(request.query_params.get("export_row_ids", "null"))
        if selected is not None:
            if not isinstance(selected, list) or len(selected) > 10000:
                raise ValueError()
            rows = rows.filter(id__in=[UUID(value) for value in selected])
        sort = json.loads(request.query_params.get("export_sort", "[]"))
        names = [column["field"] for column in columns]
        if not isinstance(sort, list) or len(sort) > 2 or any(not isinstance(item, dict) or set(item) != {"field", "direction"} or item["field"] not in names or item["direction"] not in ("asc", "desc") for item in sort):
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise ValidationError("مرتب‌سازی یا ردیف‌های خروجی معتبر نیستند.")
    now = timezone.now()
    def records():
        identifiers = iter(rows.values_list("id", flat=True).iterator(chunk_size=500))
        while chunk := list(islice(identifiers, 500)):
            extra = custom_values(request, entity, chunk, fields)
            for row in serialize(rows.filter(id__in=chunk)):
                native = native_values(row, now, statuses, priorities)
                yield [native.get(NATIVE[column["field"]], "") if column["field"] in NATIVE else extra.get(str(row["item"]["id"]), {}).get(column["field"], "") for column in columns]
    data = records()
    if sort:
        data = list(data)
        translation = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        for order in reversed(sort):
            index = names.index(order["field"])
            data.sort(key=lambda row: [(0, int(part)) if part.isdigit() else (1, part) for part in re.split(r"(\d+)", str(row[index]).translate(translation).casefold())], reverse=order["direction"] == "desc")
    output = SpooledTemporaryFile(max_size=8 * 1024 * 1024, mode="w+b")
    try:
        text = TextIOWrapper(output, encoding="utf-8-sig", newline="")
        writer = csv.writer(text, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
        writer.writerow(sanitize_csv_row([column["title"] for column in columns]))
        for row in data:
            writer.writerow(sanitize_csv_row(row))
        text.flush()
        text.detach()
        output.seek(0)
        response = FileResponse(output, as_attachment=True, filename="کارها.csv", content_type="text/csv; charset=utf-8")
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
    except Exception:
        output.close()
        raise
