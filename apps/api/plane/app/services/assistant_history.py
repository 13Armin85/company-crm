"""Short-lived, owner-scoped saved queries. Results and raw questions are never stored."""

from dataclasses import asdict
from datetime import datetime, timedelta
from uuid import uuid4

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from plane.db.models import SurfaceValues, WorkspaceMember
from . import assistant
from .access_control import has_permission
from .assistant_adapters import source_allowed
from .assistant_query import INTENTS, QueryError, QuerySpec

CODE = "assistant-history-v1"
MAX_ITEMS = 20
LIFETIME = timedelta(days=7)


def _row(workspace, viewer):
    return SurfaceValues.objects.filter(workspace=workspace, code=CODE, object_id=viewer.id).first()


def _active(row, now):
    return (
        [entry for entry in row.values.get("items", []) if datetime.fromisoformat(entry["expires_at"]) > now]
        if row
        else []
    )


def _lock_member(workspace, viewer):
    if (
        not WorkspaceMember.objects.select_for_update(of=("self",))
        .filter(
            workspace=workspace,
            member=viewer,
            is_active=True,
            member__is_active=True,
        )
        .first()
    ):
        raise PermissionDenied()


def _spec(entry):
    return QuerySpec(**entry["spec"])


def _allowed(workspace, request, spec):
    from .assistant_policy import authorize
    try:
        authorize(spec, workspace, request)
    except PermissionDenied:
        return False
    intent = INTENTS.get(spec.intent)
    if not intent or not source_allowed(intent, request.user, workspace, request):
        return False
    if spec.scope == "all":
        return has_permission(request.user, workspace, "Report.ViewAll", request=request)
    return True


def list_saved(workspace, request):
    assistant.require_enabled(request, workspace)
    return [
        {
            "id": entry["id"],
            "title": assistant.assistant_policy.capability(INTENTS[spec.intent], workspace, request)["title"],
            "saved_at": entry["saved_at"],
            "expires_at": entry["expires_at"],
        }
        for entry in _active(_row(workspace, request.user), timezone.now())
        if _allowed(workspace, request, spec := _spec(entry))
    ]


@transaction.atomic
def save(workspace, request, token):
    assistant.require_enabled(request, workspace)
    if not isinstance(token, str) or not 1 <= len(token) <= 2000:
        raise ValidationError("زمینهٔ تحلیل معتبر نیست.")
    now = timezone.now()
    try:
        spec = assistant.read_context(token, workspace, request.user)
        if not _allowed(workspace, request, spec) or INTENTS[spec.intent].source in assistant.NON_TABLE_SOURCES:
            raise PermissionDenied()
        if spec.keyword:
            raise QueryError("عبارت جست‌وجو در تاریخچه ذخیره نمی‌شود.")
        assistant.report_plan(workspace, request, spec, now)
    except QueryError as error:
        raise ValidationError(str(error)) from error
    _lock_member(workspace, request.user)
    row = _row(workspace, request.user)
    saved = _active(row, now)
    query = asdict(spec)
    previous = next((entry for entry in saved if entry["spec"] == query), None)
    entry = {
        "id": previous["id"] if previous else str(uuid4()),
        "spec": query,
        "saved_at": now.isoformat(),
        "expires_at": (now + LIFETIME).isoformat(),
    }
    remaining = [other for other in saved if other["id"] != entry["id"]]
    SurfaceValues.objects.update_or_create(
        workspace=workspace,
        code=CODE,
        object_id=request.user.id,
        defaults={"values": {"items": [entry, *remaining][:MAX_ITEMS]}},
    )
    return {"id": entry["id"]}


def restore(workspace, request, identifier):
    assistant.require_enabled(request, workspace)
    entries = _active(_row(workspace, request.user), timezone.now())
    entry = next((item for item in entries if item["id"] == str(identifier)), None)
    if not entry or not _allowed(workspace, request, spec := _spec(entry)):
        raise NotFound("تحلیل ذخیره‌شده در دسترس نیست.")
    return assistant.answer(workspace, request, token=assistant.context_token(workspace, request.user, spec))


@transaction.atomic
def delete(workspace, request, identifier):
    assistant.require_enabled(request, workspace)
    _lock_member(workspace, request.user)
    row = _row(workspace, request.user)
    items = _active(row, timezone.now())
    remaining = [entry for entry in items if entry["id"] != str(identifier)]
    if len(remaining) == len(items):
        raise NotFound("تحلیل ذخیره‌شده در دسترس نیست.")
    row.values = {"items": remaining}
    row.save(update_fields=["values", "updated_at"])
