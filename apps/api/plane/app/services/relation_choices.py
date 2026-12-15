"""Minimal reference choices use the field's scope, independently of target CRUD."""

from rest_framework.exceptions import PermissionDenied

from plane.db.models import EntityRecord
from .entity_schema import can_field, role_ids, schema_fields


def reference_rows(target, user, field, request=None):
    from .entity_records import native_queryset, record_queryset, require_action

    if field.get("config", {}).get("reference_scope") != "workspace":
        require_action(target, user, "view", request)
        return native_queryset(target, user, request) if target.adapter else record_queryset(target, user, request)
    # This scope only exposes a configured catalog's identifiers and titles.
    # Native business records and private correspondence keep their own policies.
    if target.adapter or target.view_settings.get("internal_correspondence"):
        raise PermissionDenied("اشتراک گزینه‌ها برای این نوع رکورد مجاز نیست.")
    title = schema_fields(target)[1].get(target.title_field)
    if not title or not title["is_active"] or not can_field(title, role_ids(user, target.workspace)) or any(
        title["config"].get(key) for key in ("hidden", "secret", "visible_if")
    ):
        raise PermissionDenied("مجوز مشاهده عنوان گزینه‌های این فیلد را ندارید.")
    from .project_visibility import visible_project_records

    rows = EntityRecord.objects.filter(workspace=target.workspace, entity=target)
    return visible_project_records(rows, target, user, request)
