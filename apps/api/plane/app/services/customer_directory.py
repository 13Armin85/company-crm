"""Resolve the customer directory used by ticket and support activity records."""

from plane.db.models import EntityType


def customer_entity(workspace):
    return (
        EntityType.objects.filter(
            workspace=workspace, code__in=("customer", "customers"), parent__isnull=True, is_active=True
        )
        .order_by("code")
        .first()
    )
