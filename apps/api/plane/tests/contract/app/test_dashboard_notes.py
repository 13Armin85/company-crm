"""The notes widget uses the existing revisioned, user-scoped dashboard storage."""

from copy import deepcopy

import pytest
from rest_framework.test import APIClient

from plane.db.models import User, WorkspaceMember

pytestmark = [pytest.mark.django_db, pytest.mark.contract]


def test_note_list_roundtrip_edit_delete_and_stale_revision(session_client, workspace):
    url = f"/api/workspaces/{workspace.slug}/dashboard/"
    initial = session_client.get(url)
    assert initial.status_code == 200
    tabs = deepcopy(initial.data["tabs"])
    widget = {"id": "notes-test", "type": "note", "title": "Notes", "x": 0, "y": 0, "w": 6, "h": 3,
              "config": {"text": "Legacy note"}}
    tabs[0]["widgets"].append(widget)
    legacy = session_client.put(url, {"tabs": tabs, "revision": initial.data["revision"]}, format="json")
    assert legacy.status_code == 200, legacy.data
    notes = [{"id": "new", "text": "New note", "created_at": "2026-12-06T09:00:00Z", "updated_at": "2026-12-06T09:00:00Z"},
             {"id": "legacy-note", "text": "Legacy note"}]
    widget["config"] = {"notes": notes, "text": ""}
    saved = session_client.put(url, {"tabs": tabs, "revision": legacy.data["revision"]}, format="json")
    assert saved.status_code == 200, saved.data
    refreshed = session_client.get(url)
    stored = next(item for tab in refreshed.data["tabs"] for item in tab["widgets"] if item["id"] == "notes-test")
    assert stored["config"]["notes"] == notes
    stale = session_client.put(url, {"tabs": tabs, "revision": legacy.data["revision"]}, format="json")
    assert stale.status_code == 400
    notes[0]["text"] = "Edited note"
    notes[0]["updated_at"] = "2026-12-06T10:00:00Z"
    notes.pop()
    edited = session_client.put(url, {"tabs": tabs, "revision": refreshed.data["revision"]}, format="json")
    assert edited.status_code == 200, edited.data
    current = session_client.get(url)
    stored = next(item for tab in current.data["tabs"] for item in tab["widgets"] if item["id"] == "notes-test")
    assert stored["config"]["notes"] == notes
    assert len(notes) == 1 and notes[0]["text"] == "Edited note"
    widget["config"]["notes"] = []
    deleted = session_client.put(url, {"tabs": tabs, "revision": current.data["revision"]}, format="json")
    assert deleted.status_code == 200, deleted.data
    current = session_client.get(url)
    stored = next(item for tab in current.data["tabs"] for item in tab["widgets"] if item["id"] == "notes-test")
    assert stored["config"] == {"notes": [], "text": ""}


def test_personal_note_lists_are_separate_for_each_user(session_client, workspace):
    url = f"/api/workspaces/{workspace.slug}/dashboard/"
    initial = session_client.get(url)
    tabs = deepcopy(initial.data["tabs"])
    tabs[0]["widgets"].append({"id": "private-notes", "type": "note", "x": 0, "y": 0, "w": 6, "h": 3,
                               "config": {"notes": [{"id": "private", "text": "Private owner note"}], "text": ""}})
    assert session_client.put(url, {"tabs": tabs, "revision": initial.data["revision"]}, format="json").status_code == 200
    other = User.objects.create_user(email="other-notes@example.com", username="other-notes", password="TestNotes!2026")
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=20)
    client = APIClient()
    client.force_authenticate(other)
    response = client.get(url)
    assert response.status_code == 200
    assert "Private owner note" not in str(response.data)
