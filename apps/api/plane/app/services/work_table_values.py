"""Read only the displayed work columns with the entity query's field policies."""

import re

from rest_framework.exceptions import ValidationError

from plane.app.services.entity_query import EntityQuery
from plane.app.services.entity_records import json_value, record_payload
from plane.db.models import EntityRecord


def requested_columns(request):
    raw = request.query_params.get("columns")
    if raw is None:
        return None
    columns = list(dict.fromkeys(raw.split(",")))
    if not 1 <= len(columns) <= 80 or any(not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}", code) for code in columns):
        raise ValidationError({"columns": "ستون‌های درخواستی معتبر نیستند."})
    return columns


def work_table_values(entity, user, rows, columns, request=None):
    """One projection per subtype; existing record readers remain unchanged."""
    by_id = {str(row.id): row for row in rows}
    sidecars = list(EntityRecord.objects.filter(entity=entity, source_id__in=by_id).select_related("subtype"))
    groups = {}
    for row in sidecars:
        group = groups.setdefault(row.subtype_id, {"subtype": row.subtype, "ids": []})
        group["ids"].append(row.source_id)
    result = {}
    context = {}
    for group in groups.values():
        query = EntityQuery(entity, user, request, subtype=group["subtype"], context=context)
        query.rows = query.rows.filter(source_id__in=group["ids"])
        projection = {code: query.display(code) for code in columns if query.path_allowed(code)}
        for row in query.rows.values("source_id", *projection.values()):
            result[str(row["source_id"])] = {code: json_value(row[alias]) for code, alias in projection.items()}
    # Older imported work can lack its entity sidecar; preserve the native reader.
    stored_ids = {str(row.source_id) for row in sidecars}
    for identifier in by_id.keys() - stored_ids:
        values = record_payload(entity, user, native=by_id[identifier], request=request, include_form_hidden=True,
                                contextual_labels=request is not None and request.query_params.get("include_labels") == "true")["values"]
        result[identifier] = {code: values[code] for code in columns if code in values}
    return result
