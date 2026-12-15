"""Work-list categories applied to an already authorized queryset."""
from django.db.models import Exists, OuterRef, Q
from rest_framework.exceptions import ValidationError

from plane.db.models import EntityRecord
from .entity_issue_types import SOURCE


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
