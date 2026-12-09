"""Personal event lists share calendar records; day copies preserve their source."""

from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from rest_framework.test import APIClient

from plane.app.services.work_calendar import availability
from plane.db.models import DashboardConfiguration, WorkEvent, WorkEventBookmark, WorkEventParticipant, User, WorkspaceMember
from plane.tests.contract.app.test_entity_engine import engine

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def path(workspace, suffix="event-list/"):
    return f"/api/workspaces/{workspace.slug}/work-calendar/{suffix}"


def add(engine, title="Personal event", day="2026-12-10"):
    workspace, _, client = engine
    result = client.post(path(workspace), {"title": title, "date": day}, format="json")
    assert result.status_code == 201, result.data
    return result.data


def test_widget_creation_is_a_calendar_event_without_blocking_work_time(engine):
    workspace, user, client = engine
    zone = ZoneInfo("Asia/Tehran")
    start, end = datetime(2026, 12, 10, 8, tzinfo=zone), datetime(2026, 12, 10, 16, tzinfo=zone)
    before = availability(user, start, end, workspace)
    row = add(engine)
    event = WorkEvent.objects.get(pk=row["event"]["id"])
    assert event.created_by_id == user.id
    assert event.all_day
    assert not WorkEventParticipant.objects.filter(event=event).exists()
    assert availability(user, start, end, workspace) == before
    calendar = client.get(path(workspace, ""), {"start": "2026-12-10", "end": "2026-12-10"})
    assert calendar.status_code == 200
    assert any(item["id"] == str(event.id) and item["in_events_widget"] for item in calendar.data["events"])
    layout = DashboardConfiguration.objects.get(workspace=workspace, user=user)
    assert sum(widget["type"] == "events" for tab in layout.tabs for widget in tab["widgets"]) == 1


def test_completed_events_go_to_the_end_and_can_be_reopened(engine):
    workspace, _, client = engine
    early, late = add(engine, "Early", "2026-12-10"), add(engine, "Late", "2026-12-11")
    event_id = early["event"]["id"]
    result = client.patch(path(workspace, f"event-list/{event_id}/"), {"completed": True}, format="json")
    assert result.status_code == 200, result.data
    timestamp = result.data["completed_at"]
    assert timestamp
    assert [row["event"]["title"] for row in client.get(path(workspace)).data["results"]] == ["Late", "Early"]
    repeated = client.patch(path(workspace, f"event-list/{event_id}/"), {"completed": True}, format="json")
    assert repeated.data["completed_at"] == timestamp
    restored = client.patch(path(workspace, f"event-list/{event_id}/"), {"completed": False}, format="json")
    assert restored.status_code == 200 and restored.data["completed_at"] is None
    assert client.get(path(workspace)).data["results"][0]["event"]["id"] == event_id
    assert WorkEvent.objects.get(pk=event_id).status == "planned"


def test_calendar_registration_is_idempotent_and_restores_removed_bookmarks(engine):
    workspace, user, client = engine
    row = add(engine)
    event_id = row["event"]["id"]
    for _ in range(2):
        response = client.post(path(workspace), {"event_id": event_id}, format="json")
        assert response.status_code == 201
    assert WorkEventBookmark.all_objects.filter(workspace=workspace, user=user, event_id=event_id).count() == 1
    assert client.delete(path(workspace, f"event-list/{event_id}/")).status_code == 204
    assert not client.get(path(workspace)).data["results"]
    calendar = client.get(path(workspace, ""), {"start": "2026-12-10", "end": "2026-12-10"})
    assert any(item["id"] == event_id for item in calendar.data["events"])
    assert client.post(path(workspace), {"event_id": event_id}, format="json").status_code == 201
    assert WorkEventBookmark.all_objects.filter(workspace=workspace, user=user, event_id=event_id).count() == 1


def test_day_copy_preserves_original_and_retry_does_not_duplicate(engine):
    workspace, _, client = engine
    original = add(engine)
    event_id = original["event"]["id"]
    body = {"date": "2026-12-12", "remove_original": False}
    response = client.post(path(workspace, f"events/{event_id}/copy/"), body, format="json")
    assert response.status_code == 201, response.data
    copy = response.data["event"]
    assert copy["id"] != event_id
    assert copy["starts_at"].startswith("2026-12-12T00:00:00")
    assert copy["ends_at"].startswith("2026-12-13T00:00:00")
    assert WorkEvent.objects.get(pk=event_id).status == "planned"
    repeated = client.post(path(workspace, f"events/{event_id}/copy/"), body, format="json")
    assert repeated.status_code == 201 and repeated.data["event"]["id"] == copy["id"]
    assert WorkEvent.objects.filter(copied_from_id=event_id).count() == 1
    for day, expected_id in [("2026-12-10", event_id), ("2026-12-12", copy["id"])]:
        result = client.get(path(workspace, ""), {"start": day, "end": day})
        assert any(item["id"] == expected_id for item in result.data["events"])
    assert len(client.get(path(workspace)).data["results"]) == 2


def test_only_explicit_remove_original_cancels_the_source(engine):
    workspace, _, client = engine
    row = add(engine)
    event_id = row["event"]["id"]
    response = client.post(path(workspace, f"events/{event_id}/copy/"), {"date": "2026-12-14", "remove_original": True}, format="json")
    assert response.status_code == 201, response.data
    assert WorkEvent.objects.get(pk=event_id).status == "cancelled"
    assert WorkEvent.objects.get(pk=response.data["event"]["id"]).status == "planned"


def test_copy_preserves_local_hours_and_duration_across_midnight(engine):
    workspace, user, client = engine
    result = client.post(path(workspace, "events/"), {
        "kind": "event", "title": "Night work", "all_day": False,
        "starts_at": "2026-12-10T23:00:00+03:30", "ends_at": "2026-12-11T01:15:00+03:30",
        "participant_ids": [str(user.id)],
    }, format="json")
    assert result.status_code == 201, result.data
    event_id = result.data["event"]["id"]
    copy = client.post(path(workspace, f"events/{event_id}/copy/"), {"date": "2026-12-31"}, format="json")
    assert copy.status_code == 201, copy.data
    assert copy.data["event"]["starts_at"] == "2026-12-31T23:00:00+03:30"
    assert copy.data["event"]["ends_at"] == "2027-01-01T01:15:00+03:30"


def test_private_events_and_completion_are_isolated_between_accounts(engine):
    workspace, _, client = engine
    row = add(engine)
    other = User.objects.create(username="event-other", email="event-other@example.test")
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=20)
    attacker = APIClient(); attacker.force_authenticate(other)
    event_id = row["event"]["id"]
    assert attacker.get(path(workspace)).data["results"] == []
    assert attacker.post(path(workspace), {"event_id": event_id}, format="json").status_code == 403
    assert attacker.patch(path(workspace, f"event-list/{event_id}/"), {"completed": True}, format="json").status_code == 404
    assert attacker.post(path(workspace, f"events/{event_id}/copy/"), {"date": "2026-12-11"}, format="json").status_code == 403
    assert client.get(path(workspace)).data["results"][0]["completed"] is False


def test_shared_event_completion_is_personal_and_participant_copy_cannot_remove_source(engine):
    workspace, user, client = engine
    other = User.objects.create(username="event-participant", email="event-participant@example.test")
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=15)
    event = WorkEvent(workspace=workspace, kind="meeting", title="Shared meeting",
                      starts_at=datetime(2026, 12, 10, 9, tzinfo=ZoneInfo("Asia/Tehran")),
                      ends_at=datetime(2026, 12, 10, 10, tzinfo=ZoneInfo("Asia/Tehran")))
    event.save(created_by_id=user.id)
    for participant in [user, other]:WorkEventParticipant.objects.create(event=event, user=participant)
    member = APIClient();member.force_authenticate(other)
    for actor in [client, member]:
        response = actor.post(path(workspace), {"event_id": str(event.id)}, format="json")
        assert response.status_code == 201, response.data
    completed = client.patch(path(workspace, f"event-list/{event.id}/"), {"completed": True}, format="json")
    assert completed.status_code == 200
    assert member.get(path(workspace)).data["results"][0]["completed"] is False
    assert member.post(path(workspace, f"events/{event.id}/copy/"), {"date": "2026-12-11", "remove_original": True}, format="json").status_code == 403
    copied = member.post(path(workspace, f"events/{event.id}/copy/"), {"date": "2026-12-11"}, format="json")
    assert copied.status_code == 201, copied.data
    assert {row["id"] for row in copied.data["event"]["participants"]} == {str(other.id)}
    event.refresh_from_db()
    assert event.status == "planned"


@pytest.mark.parametrize("body", [{"title": "", "date": "2026-12-10"}, {"title": "x", "date": "bad"}, {"title": "x", "date": "9999-12-31"}, {"title": ["x"], "date": "2026-12-10"}])
def test_invalid_widget_event_is_atomic(engine, body):
    workspace, _, client = engine
    assert client.post(path(workspace), body, format="json").status_code == 400
    assert not WorkEvent.objects.filter(workspace=workspace).exists()


def test_malformed_ids_and_completion_values_do_not_raise_server_errors(engine):
    workspace, _, client = engine
    assert client.post(path(workspace), {"event_id": "invalid"}, format="json").status_code == 404
    assert client.post(path(workspace), {"event_id": str(uuid4())}, format="json").status_code == 404
    row = add(engine)
    for completed in ["true", 1, None]:
        assert client.patch(path(workspace, f"event-list/{row['event']['id']}/"), {"completed": completed}, format="json").status_code == 400


def test_widget_list_fetches_one_page_at_a_time(engine):
    workspace, user, client = engine
    for index in range(24):
        event = WorkEvent(workspace=workspace, kind="event", title=f"Event {index}", all_day=True,
                          starts_at=datetime(2026, 12, 10, tzinfo=ZoneInfo("Asia/Tehran")), ends_at=datetime(2026, 12, 11, tzinfo=ZoneInfo("Asia/Tehran")))
        event.save(created_by_id=user.id)
        WorkEventBookmark.objects.create(workspace=workspace, user=user, event=event)
    first = client.get(path(workspace)).data
    second = client.get(path(workspace), {"page": 2}).data
    assert len(first["results"]) == 20 and first["has_more"]
    assert len(second["results"]) == 4 and not second["has_more"]
    assert {row["id"] for row in first["results"]}.isdisjoint(row["id"] for row in second["results"])
