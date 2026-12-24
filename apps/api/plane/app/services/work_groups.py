"""Work-list categories applied to an already authorized queryset."""
from django.db.models import Exists, OuterRef, Q
from rest_framework.exceptions import ValidationError

from uuid import UUID
from plane.db.models import EntityRecord, EntityType, IssueType
from .entity_issue_types import SOURCE


def filter_ticket_types(rows, codes, workspace):
    """Use configured subtype identities, with native fallback for imported tickets."""
    if not codes:
        return rows
    if codes == ["__none__"]:
        return rows.none()
    if len(codes) > 100 or any(not isinstance(code, str) or not code or len(code) > 100 for code in codes):
        raise ValidationError({"ticket_types": "حداکثر ۱۰۰ نوع تیکت معتبر انتخاب کنید."})
    selected = set(codes)
    subtypes = list(EntityType.objects.filter(
        workspace__slug=workspace, parent__code="ticket", parent__parent__isnull=True, is_active=True, code__in=selected,
    ).values("id", "code"))
    if {subtype["code"] for subtype in subtypes} != selected:
        raise ValidationError({"ticket_types": "نوع تیکت انتخاب‌شده فعال نیست یا در این شرکت وجود ندارد."})
    imported_ids = []
    for subtype in subtypes:
        if subtype["code"].startswith("issue-type-"):
            try:
                imported_ids.append(UUID(subtype["code"].removeprefix("issue-type-")))
            except ValueError:
                continue
    native_ids = IssueType.objects.filter(workspace__slug=workspace).filter(
        Q(external_source=SOURCE, external_id__in=selected) | Q(pk__in=imported_ids)
    ).values("id")
    records = EntityRecord.objects.filter(
        workspace__slug=workspace, entity__code="ticket", entity__parent__isnull=True, source_id=OuterRef("pk"),
    )
    return rows.filter(
        Q(Exists(records.filter(subtype_id__in=[subtype["id"] for subtype in subtypes])))
        | (~Q(Exists(records.filter(subtype__isnull=False))) & Q(type_id__in=native_ids))
    )


def filter_work_group(rows, group, workspace):
    if not group:
        return rows
    if group not in {"tickets", "administrative"}:
        raise ValidationError({"work_group": "نوع فهرست را از «تیکت‌ها» یا «کارهای اداری» انتخاب کنید."})
    records = EntityRecord.objects.filter(
        workspace__slug=workspace, entity__code="ticket", entity__parent__isnull=True,
        source_id=OuterRef("pk"),
    )
    administrative = Q(Exists(records.filter(subtype__code="ticket-administrative"))) | (
        ~Q(Exists(records.filter(subtype__isnull=False)))
        & Q(type__external_source=SOURCE, type__external_id="ticket-administrative")
    )
    return rows.filter(administrative if group == "administrative" else ~administrative)
