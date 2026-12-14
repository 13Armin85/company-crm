"""Shared, batched presentation for project work and standalone work records."""
from rest_framework import serializers


class WorkNumberListSerializer(serializers.ListSerializer):
    def to_representation(self, data):
        items = list(data)
        if hasattr(self.child, "get_assignee_details"):
            from plane.app.services.work_recipients import prefetch_recipients

            prefetch_recipients(items)
        from plane.db.models import EntityRecord

        self.child._work_numbers = {
            row["source_id"]: row["number"]
            for row in EntityRecord.objects.filter(
                entity__code="ticket", entity__parent__isnull=True,
                source_id__in=[item.id for item in items],
            ).values("source_id", "number")
        }
        return super().to_representation(items)


