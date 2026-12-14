"""Read only the displayed work columns with the entity query's field policies."""

import re

from rest_framework.exceptions import ValidationError

from plane.app.services.entity_query import EntityQuery
from plane.app.services.entity_records import json_value, record_payload
from .entity_schema import schema_fields, role_ids, can_field
from .work_recipients import presentation_source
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
    root_fields = None
    for group in groups.values():
        query = EntityQuery(entity, user, request, subtype=group["subtype"], context=context)
        query.rows = query.rows.filter(source_id__in=group["ids"])
        projection = {}
        for code in columns:
            if query.path_allowed(code):
                projection[code] = query.display(code)
                continue
            if root_fields is None:
                roles = role_ids(user, entity.workspace)
                root_fields = {key: field for key, field in schema_fields(entity)[1].items()
                               if field["is_active"] and can_field(field, roles) and not field["config"].get("secret")}
            root_field = root_fields.get(code)
            source = presentation_source(entity, root_field) if root_field else None
            # Match explicit native bindings, never infer equivalence from a field title or type.
            matches = [key for key, field in query.fields.items() if source and presentation_source(entity, field) == source]
            if len(matches) == 1 and query.path_allowed(matches[0]):
                projection[code] = query.display(matches[0])
        for row in query.rows.values("source_id", *projection.values()):
            result[str(row["source_id"])] = {code: json_value(row[alias]) for code, alias in projection.items()}
    # Older imported work can lack its entity sidecar; preserve the native reader.
    stored_ids = {str(row.source_id) for row in sidecars}
    missing = by_id.keys() - stored_ids
    fallback_fields = {}
    if missing:
        from .work_recipients import prefetch_recipients

        fallback_fields = schema_fields(entity)[1]
        prefetch_recipients([by_id[identifier] for identifier in missing])
    for identifier in missing:
        values = record_payload(entity, user, native=by_id[identifier], request=request, include_form_hidden=True,
                                contextual_labels=request is not None and request.query_params.get("include_labels") == "true")["values"]
        result[identifier] = {code: values[code] for code in columns if code in values}
        from .entity_schema import is_ticket_recipient_alias
        from .work_recipients import current_recipients

        for code in result[identifier]:
            if code in fallback_fields and is_ticket_recipient_alias(entity, fallback_fields[code]):
                recipients = [str(user.pk) for user in current_recipients(by_id[identifier])]
                result[identifier][code] = recipients if len(recipients) > 1 else next(iter(recipients), None)
    return result
