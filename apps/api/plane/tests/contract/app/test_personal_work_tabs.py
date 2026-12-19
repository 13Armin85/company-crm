from datetime import timedelta

import pytest
from django.utils import timezone

from plane.app.services import ticket_core as core
from plane.db.models import Issue
from .test_ticket_five import org, ticket, client_for

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_simple_personal_tabs_keep_scopes_deadlines_and_referral_direction(org):
    user = org["employee"]
    owned = ticket(org, user, creator=org["colleague"], name="owned")
    due_today = ticket(org, user, name="today")
    overdue = ticket(org, user, name="overdue")
    timed_overdue = ticket(org, user, name="timed-overdue")
    sent = ticket(org, user, creator=user, name="sent")
    closed = ticket(org, user, name="closed")
    unrelated = ticket(org, org["colleague"], creator=org["colleague"], name="unrelated")
    now = timezone.now()
    Issue.objects.filter(pk=overdue.pk).update(target_date=timezone.localdate() - timedelta(days=1))
    Issue.objects.filter(pk=due_today.pk).update(target_date=timezone.localdate())
    Issue.objects.filter(pk=timed_overdue.pk).update(status='in_progress',target_started_at=now-timedelta(hours=2),target_anchor_at=now - timedelta(hours=2), target_at=now - timedelta(hours=1))
    Issue.objects.filter(pk=closed.pk).update(status="done", completed_at=now, target_date=timezone.localdate() - timedelta(days=2))
    core.refer(org["workspace"], user, sent.id, {"user_id": str(org["manager"].id)})
    client = client_for(user)
    url = f'/api/workspaces/{org["workspace"].slug}/tasks/table/'
    def rows(tab):
        response = client.get(url, {"view": "mine", "tab": tab})
        assert response.status_code == 200, response.data
        return {str(row["item"]["id"]) for row in response.data["results"]}, response.data
    all_ids, data = rows("history")
    assert all_ids == {str(row.id) for row in [owned, due_today, overdue, timed_overdue, sent, closed]}
    assert str(unrelated.id) not in all_ids
    assert rows("mine")[0] == {str(row.id) for row in [owned, due_today, overdue, timed_overdue]}
    assert rows("overdue")[0] == {str(overdue.id), str(timed_overdue.id)}
    assert rows("referred")[0] == {str(sent.id)}
    assert rows("done")[0] == {str(closed.id)}
    assert data["tab_counts"]["mine"] == 4 and data["tab_counts"]["overdue"] == 2
    core.refer(org["workspace"], org["manager"], sent.id, {"user_id": str(user.id)})
    assert rows("referred")[0] == set()
    assert str(sent.id) in rows("mine")[0]
