from datetime import timedelta

import pytest
from django.utils import timezone

from plane.db.models import EntityRecord, EntityType, Issue
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_recent_tasks_orders_by_latest_native_or_record_change_before_limiting(org):
    workspace = org["workspace"]
    entity = EntityType.objects.get(workspace=workspace, code="ticket")
    now = timezone.now()
    items = [ticket(org, org["employee"], name=f"item-{index}") for index in range(4)]
    for index, item in enumerate(items):
        when = now - timedelta(days=4-index)
        Issue.objects.filter(pk=item.pk).update(created_at=when, updated_at=when)
        EntityRecord.objects.update_or_create(
            workspace=workspace, entity=entity, source_id=item.id,
            defaults={"number": f"REC-{index}", "created_by": org["employee"]},
        )
        EntityRecord.objects.filter(entity=entity, source_id=item.id).update(created_at=when, updated_at=when)
    # An old ticket changed through the native API must beat a newer untouched one.
    Issue.objects.filter(pk=items[0].pk).update(updated_at=now)
    # Changes saved by the form engine also move their ticket to the top.
    EntityRecord.objects.filter(entity=entity, source_id=items[1].id).update(updated_at=now + timedelta(seconds=1))
    client = client_for(org["employee"])
    response = client.post(
        f"/api/workspaces/{workspace.slug}/dashboard/widgets/data/",
        {"widget": {"type": "table", "title": "recent", "config": {"entity": "ticket", "rows": 3}}},
        format="json",
    )
    assert response.status_code == 200, response.data
    assert [str(row["id"]) for row in response.data["results"]] == [str(items[i].id) for i in (1, 0, 3)]
