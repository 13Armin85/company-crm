"""Reconcile personal operational suggestions with live report results."""

from datetime import datetime, timedelta
from types import SimpleNamespace

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from plane.db.models import SurfaceValues, WorkspaceMember
from . import assistant
from .access_control import has_permission
from .crm_notifications import notify_members

STATE_CODE = "assistant-insights-v1"
SENDER = "crm:assistant"
TRANSITIONS = {"acknowledge": "acknowledged", "snooze": "snoozed", "dismiss": "dismissed", "reopen": "active"}


def allowed(workspace, request):
    return (
        settings.CRM_ASSISTANT_INSIGHTS_ENABLED
        and assistant.enabled(request, workspace)
        and has_permission(
            request.user,
            workspace,
            "Assistant.Insight.View",
            request=request,
        )
    )


def _member(workspace, viewer):
    return WorkspaceMember.objects.filter(
        workspace=workspace, member=viewer, is_active=True, member__is_active=True, member__is_bot=False
    )


def _state(workspace, actor):
    return SurfaceValues.objects.filter(workspace=workspace, code=STATE_CODE, object_id=actor.id)


def list_insights(workspace, request):
    if not allowed(workspace, request):
        raise PermissionDenied("مجوز مشاهدهٔ پیشنهادهای دستیار را ندارید.")
    row = _state(workspace, request.user).first()
    if not row:
        return []
    now = timezone.now()
    current = assistant.briefing(workspace, request, now)
    return [
        {
            **metric,
            "id": metric["key"],
            "detected_at": state["detected_at"],
            "state": "active"
            if state["state"] == "snoozed" and datetime.fromisoformat(state["until"]) <= now
            else state["state"],
            "snoozed_until": state.get("until"),
        }
        for metric in current["metrics"]
        if metric["status"] == "ok"
        and metric["value"]
        and (state := row.values.get(metric["key"]))
        and state["state"] != "resolved"
    ]


@transaction.atomic
def transition(workspace, request, key, action):
    if not allowed(workspace, request):
        raise PermissionDenied()
    if not isinstance(action, str) or action not in TRANSITIONS:
        raise ValidationError("وضعیت پیشنهاد معتبر نیست.")
    if not any(item["id"] == key for item in list_insights(workspace, request)):
        raise NotFound("در محدودهٔ دسترسی شما یافت نشد.")
    if not _member(workspace, request.user).select_for_update().first():
        raise PermissionDenied()
    row = _state(workspace, request.user).first()
    if not row or key not in row.values or row.values[key]["state"] == "resolved":
        raise NotFound("در محدودهٔ دسترسی شما یافت نشد.")
    state = row.values[key]
    state["state"] = TRANSITIONS[action]
    state["until"] = (timezone.now() + timedelta(days=1)).isoformat() if action == "snooze" else None
    row.save(update_fields=["values", "updated_at"])


def refresh(workspace, viewer):
    request = SimpleNamespace(user=viewer)
    if not allowed(workspace, request) or not _member(workspace, viewer).exists():
        return
    result = assistant.briefing(workspace, request)
    checked_at = datetime.fromisoformat(result["as_of"])
    current = {metric["key"]: bool(metric["value"]) for metric in result["metrics"] if metric["status"] == "ok"}
    if not current:
        return
    with transaction.atomic():
        if not _member(workspace, viewer).select_for_update().first():
            return
        fresh_request = SimpleNamespace(user=viewer)
        if not allowed(workspace, fresh_request):
            return
        row = _state(workspace, viewer).first()
        values = row.values if row else {}
        last_checked = values.get("_checked_at")
        if last_checked and datetime.fromisoformat(last_checked) >= checked_at:
            return
        opened = False
        for key, detected in current.items():
            state = values.get(key)
            if detected and (not state or state["state"] == "resolved"):
                values[key] = {"state": "active", "detected_at": checked_at.isoformat(), "until": None}
                opened = True
            elif not detected and state:
                state.update(state="resolved", until=None)
        if not row and not opened:
            return
        values["_checked_at"] = checked_at.isoformat()
        SurfaceValues.objects.update_or_create(
            workspace=workspace, code=STATE_CODE, object_id=viewer.id, defaults={"values": values}
        )
        if opened:
            # The inbox entry carries only a generic entry point. Evidence is queried when opened.
            notify_members(
                workspace.id,
                [viewer.id],
                actor_id=None,
                sender=SENDER,
                entity_name="assistant",
                title="پیشنهاد جست و جوی هوشمند",
                message="پیشنهادهای جاری را در جست و جوی هوشمند بررسی کنید.",
            )
