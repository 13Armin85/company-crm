from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from plane.app.services import assistant, assistant_insights
from plane.app.services.assistant_query import EXTRA_INTENTS, QueryError, QuerySpec
from plane.db.models import (
    EntityType,
    Issue,
    IssueAssignee,
    Notification,
    SurfaceValues,
    TicketRoleQueueEntry,
    User,
    WorkflowDefinition,
    WorkflowInstance,
    WorkflowStepRun,
    WorkflowVersion,
    Workspace,
    WorkspaceMember,
)
from plane.tests.contract.app.test_entity_engine import engine as engine


pytestmark = [pytest.mark.django_db, pytest.mark.contract]


@pytest.fixture(autouse=True)
def clear_throttle():
    cache.clear()
    yield
    cache.clear()


def endpoint(workspace, path):
    return f"/api/workspaces/{workspace.slug}/{path}"


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_authorized_navigation_widget_and_native_ticket_count(engine):
    workspace, actor, client = engine
    now = timezone.now()
    issue = Issue(
        workspace=workspace,
        name="کار تست",
        status="in_progress",
        priority="urgent",
        target_started_at=now - timedelta(days=2),
        target_anchor_at=now - timedelta(days=2),
        target_at=now - timedelta(days=1),
        target_minutes=60,
    )
    issue.save(created_by_id=actor.pk)
    other = User.objects.create(username="assistant-assignee", email="assistant-assignee@example.test")
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=15)
    for user in (actor, other):
        IssueAssignee.objects.create(workspace=workspace, issue=issue, assignee=user)
    original = Issue.objects.filter(workspace=workspace).count()
    result = client.post(endpoint(workspace, "assistant/ask/"), {"question": "تعداد کارهای من"}, format="json")
    assert result.status_code == 200, result.data
    assert result.data["table"]["total"] == 1
    assert result.data["table"]["rows"][0]["link"] == f"/edit/ticket/{issue.pk}"
    assert Issue.objects.filter(workspace=workspace).count() == original
    navigation = client.get(endpoint(workspace, "navigation/")).data
    assert any(item["id"] == "assistant" for item in navigation["categories"])
    dashboard = client.get(endpoint(workspace, "dashboard/")).data
    assert {"type": "assistant", "title": "جست و جوی هوشمند"} in dashboard["gallery"]
    response = client.post(
        endpoint(workspace, "dashboard/widgets/"),
        {
            "type": "assistant",
            "tab_id": dashboard["tabs"][0]["id"],
            "revision": dashboard["revision"],
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    data = client.post(endpoint(workspace, "dashboard/widgets/data/"), {"widget": {"type": "assistant"}}, format="json")
    assert data.status_code == 200, data.data
    overdue = next(item for item in data.data["metrics"] if item["key"] == "tickets.overdue")
    assert overdue["value"] == 1
    assert overdue["evidence"][0]["link"] == f"/edit/ticket/{issue.pk}"


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_signed_context_bound_to_actor_and_workspace_and_rejected_without_grants(engine):
    workspace, actor, client = engine
    token = assistant.context_token(workspace, actor, QuerySpec("tickets.list"))
    other = User.objects.create(username="assistant-denied", email="assistant-denied@example.test")
    WorkspaceMember.objects.create(workspace=workspace, member=other, role=15)
    for ws, user in ((workspace, other), (SimpleNamespace(id="other-workspace"), actor)):
        with pytest.raises(QueryError):
            assistant.read_context(token, ws, user)
    unauthorized = APIClient()
    unauthorized.force_authenticate(other)
    for path in ("assistant/capabilities/", "assistant/summary/"):
        assert unauthorized.get(endpoint(workspace, path)).status_code == 200
    assert unauthorized.get(endpoint(workspace, "assistant/insights/")).status_code == 403
    replay = unauthorized.post(endpoint(workspace, "assistant/ask/"), {"context": token}, format="json")
    assert replay.status_code == 200 and replay.data["status"] == "clarification_required"
    assert "table" not in replay.data
    assert client.post(endpoint(workspace, "assistant/ask/"), {"definition": {}}, format="json").status_code == 400
    separate = Workspace.objects.create(name="Separate Workspace", owner=other, slug="assistant-other-workspace")
    assert client.post(endpoint(separate, "assistant/ask/"), {"context": token}, format="json").status_code == 403


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_export_recomputes_scope_and_escapes_spreadsheet_cells(engine):
    workspace, actor, client = engine
    Issue(workspace=workspace, name="=1+1").save(created_by_id=actor.pk)
    result = client.post(endpoint(workspace, "assistant/ask/"), {"question": "تعداد کارهای من"}, format="json")
    response = client.post(
        endpoint(workspace, "assistant/export/"),
        {
            "context": result.data["context"],
            "format": "csv",
        },
        format="json",
    )
    assert response.status_code == 200
    assert "'=1+1" in b"".join(response.streaming_content).decode("utf-8-sig")
    excel = client.post(
        endpoint(workspace, "assistant/export/"),
        {"context": result.data["context"], "format": "xlsx"},
        format="json",
    )
    assert excel.status_code == 200
    workbook = load_workbook(BytesIO(b"".join(excel.streaming_content)), read_only=True)
    try:
        assert workbook.active["B2"].value == "'=1+1"
    finally:
        workbook.close()


@override_settings(CRM_ASSISTANT_ENABLED=False, CRM_ASSISTANT_INSIGHTS_ENABLED=True)
def test_disabled_feature_hides_route_and_gallery(engine):
    workspace, _, client = engine
    assert client.get(endpoint(workspace, "assistant/capabilities/")).status_code == 403
    assert all(item["id"] != "assistant" for item in client.get(endpoint(workspace, "navigation/")).data["categories"])
    assert all(item["type"] != "assistant" for item in client.get(endpoint(workspace, "dashboard/")).data["gallery"])


@override_settings(CRM_ASSISTANT_ENABLED=True, CRM_ASSISTANT_INSIGHTS_ENABLED=True)
def test_reconciliation_preserves_dismissal_and_does_not_duplicate_notifications(engine, monkeypatch):
    workspace, actor, client = engine
    key = "tickets.overdue"
    values = {"as_of": "2026-12-13T10:00:00+03:30", "metrics": [{"key": key, "status": "ok", "value": 1}]}
    monkeypatch.setattr(assistant, "briefing", lambda *args: values)
    assistant_insights.refresh(workspace, actor)
    assistant_insights.refresh(workspace, actor)
    assert Notification.objects.filter(receiver=actor, sender=assistant_insights.SENDER).count() == 1
    response = client.patch(endpoint(workspace, f"assistant/insights/{key}/"), {"action": "dismiss"}, format="json")
    assert response.status_code == 204
    values["as_of"] = "2026-12-13T10:15:00+03:30"
    assistant_insights.refresh(workspace, actor)
    assert client.get(endpoint(workspace, "assistant/insights/")).data["insights"][0]["state"] == "dismissed"
    assert Notification.objects.filter(receiver=actor, sender=assistant_insights.SENDER).count() == 1


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_extended_catalog_executes_each_report_plan(engine):
    workspace, actor, _ = engine
    skipped = {"support.by_issue", "tickets.deadline_detail", "tickets.delay_reason", "daily.keyword", "entities.query",'search.content'}
    for intent in EXTRA_INTENTS:
        if intent.key in skipped:
            continue
        response = assistant.answer(workspace, SimpleNamespace(user=actor), question=intent.examples[0])
        assert response["status"] in {"ok", "no_data", "clarification_required"}, response
        assert response.get("intent") == intent.key or intent.source == "support", response


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_workflow_and_queue_report_reuse_business_visibility(engine):
    workspace, actor, client = engine
    now = timezone.now()
    issue = Issue(workspace=workspace, name="کار در صف")
    issue.save(created_by_id=actor.pk)
    TicketRoleQueueEntry.objects.create(issue=issue)
    entity = EntityType.objects.get(workspace=workspace, code="ticket")
    definition, _ = WorkflowDefinition.objects.get_or_create(
        workspace=workspace,
        entity=entity,
        kind="standard",
        defaults={"title": "گردش‌کار نمونه"},
    )
    version = WorkflowVersion.objects.create(definition=definition, number=999, status="retired")
    instance = WorkflowInstance.objects.create(
        workspace=workspace,
        entity=entity,
        record_id=issue.pk,
        definition=definition,
        version=version,
        current_step="step",
        status="running",
        subject=actor,
    )
    WorkflowStepRun.objects.create(
        instance=instance,
        version=version,
        step_code="step",
        step_title="بررسی",
        assignee=actor,
        entered_at=now - timedelta(days=2),
        target_at=now - timedelta(days=1),
    )
    for question in ("صف ارجاع", "کارتابل گردش کار", "مرحله های دیرکرده"):
        response = client.post(endpoint(workspace, "assistant/ask/"), {"question": question}, format="json")
        assert response.status_code == 200 and response.data["table"]["total"] == 1, response.data
        assert response.data["table"]["rows"][0]["link"] == f"/edit/ticket/{issue.pk}"
    assert WorkflowStepRun.objects.get(instance=instance).status == "active"


@override_settings(CRM_ASSISTANT_ENABLED=True)
def test_history_stores_query_only_and_recomputes_before_restore(engine):
    workspace, actor, client = engine
    question = {"question": "تعداد کارهای من"}
    ask = endpoint(workspace, "assistant/ask/")
    history = endpoint(workspace, "assistant/conversations/")
    response = client.post(ask, question, format="json")
    saved = client.post(history, {"context": response.data["context"]}, format="json")
    assert saved.status_code == 201, saved.data
    stored = SurfaceValues.objects.get(workspace=workspace, object_id=actor.id, code="assistant-history-v1").values
    assert "table" not in stored["items"][0] and question["question"] not in str(stored)
    issue = Issue(workspace=workspace, name="یک کار جدید")
    issue.save(created_by_id=actor.pk)
    detail = f"{history}{saved.data['id']}/"
    restored = client.get(detail)
    assert restored.status_code == 200 and restored.data["table"]["total"] == 1
    assert client.delete(detail).status_code == 204
    assert client.get(detail).status_code == 404
