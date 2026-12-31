"""Read and deliver notifications from the same committed table used by the web."""
from datetime import timedelta
from html import unescape
import re
import unicodedata

from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone
from django.utils.html import strip_tags
from rest_framework.exceptions import NotFound, PermissionDenied

from plane.app.services.crm_notifications import (
    _may_view_notification, mark_notification_read, mark_notification_rows_read, preference_field, required_preferences,
)
from plane.app.services.project_visibility import visible_projects
from plane.app.serializers.notification import NotificationSerializer
from plane.app.views.notification.base import visible_assistant_notifications
from plane.db.models import BaleBinding, BaleOutbox, Notification, Project, UserNotificationPreference
from .binding import permitted
from .config import web_url
from .presentation import display_moment, number, plain


def rows(binding, request):
    base = Notification.objects.filter(workspace=binding.workspace, receiver=binding.user, archived_at__isnull=True)
    base = base.filter(Q(snoozed_till__isnull=True) | Q(snoozed_till__lte=timezone.now()))
    return visible_assistant_notifications(base, request, binding.workspace.slug)


def event_data(notice):
    raw = notice.data if isinstance(notice.data, dict) else {}
    return {
        name: raw[name] for name in ("issue_activity", "issue", "crm_event")
        if isinstance(raw.get(name), dict)
    }


def allowed(binding, notice, request):
    if notice.receiver_id != binding.user_id or notice.workspace_id != binding.workspace_id:
        return False
    if notice.project_id and not visible_projects(
        Project.objects.filter(pk=notice.project_id, workspace=binding.workspace), binding.user, binding.workspace.slug
    ).exists():
        return False
    data = event_data(notice)
    switches = required_preferences(notice.sender, data)
    preferences = UserNotificationPreference.objects.filter(user=binding.user).filter(
        Q(workspace__isnull=True) | Q(workspace=binding.workspace)
    ).filter(Q(project__isnull=True) | Q(project_id=notice.project_id))
    if any(not getattr(pref, name, True) for pref in preferences for name in switches):
        return False
    return _may_view_notification(
        binding.user, binding.workspace_id, notice.entity_name, notice.entity_identifier,
        notice.sender, data,
    )


def candidates(binding, request, *, page=1, size=10):
    # Deny source access before the item can be addressed by any chat command.
    visible = []
    for notice in rows(binding, request).order_by("-created_at", "-id").iterator(chunk_size=80):
        if allowed(binding, notice, request):
            visible.append(notice)
        if len(visible) >= page * size + 1:
            break
    return visible[(page - 1) * size : page * size], len(visible) > page * size


def mark_read(binding, request, identifier=None):
    scope = rows(binding, request).filter(read_at__isnull=True)
    if identifier:
        notice = scope.filter(pk=identifier).first()
        if not notice or not allowed(binding, notice, request):
            return 0
        mark_notification_read(notice)
        return 1
    ids = [notice.pk for notice in scope.iterator(chunk_size=80) if allowed(binding, notice, request)]
    return mark_notification_rows_read(scope.filter(pk__in=ids))


_LABELS = {
    "property_change": "تغییر مشخصات کار", "state_change": "تغییر وضعیت کار", "comment": "دیدگاه جدید",
    "mention": "اشاره به شما", "issue_completed": "تکمیل تیکت", "crm_routing": "ارجاع یا مسیریابی تیکت",
    "crm_ticket_status": "تغییر وضعیت تیکت", "crm_workflow_action": "اقدام گردش‌کار",
    "crm_correspondence_action": "اقدام مکاتبات", "crm_correspondence_result": "نتیجهٔ مکاتبات",
    "crm_leave_result": "نتیجهٔ مرخصی", "crm_deadline": "مهلت انجام کار",
    "crm_daily_report": "گزارش روزانه", "crm_portal": "پرتال", "crm_security": "اعلان امنیتی", "crm_team": "اعلان تیم",
}


def destination(notice=None, *, details=False) -> str:
    path = "inbox"
    if notice and details:
        if notice.entity_identifier and notice.entity_name == "leave_request":
            path = f"leave-requests/{notice.entity_identifier}"
        elif notice.entity_identifier and notice.entity_name in {"issue", "workspace_task"}:
            path = f"edit/ticket/{notice.entity_identifier}"
    return web_url(path)


def clean_text(value) -> str:
    """Plain text only: preserve paragraphs, remove HTML and invisible controls."""
    raw = re.sub(r"<br\s*/?>|</(?:p|div|li|h[1-6])\s*>", "\n", str(value or ""), flags=re.IGNORECASE)
    raw = unescape(strip_tags(raw))
    return "\n".join(
        " ".join("".join(char for char in line if char == "\u200c" or unicodedata.category(char)[0] != "C").split())
        for line in raw.splitlines()
    ).strip()


def title(notice, *, details=False) -> str:
    if not notice:
        return "اعلان جدید در سامانه"
    text = clean_text(notice.title)
    # Use the user's Persian title; replace generated English activity labels.
    if re.search(r"[آ-ی]", text):
        return text[:130]
    return _LABELS.get(preference_field(notice.sender, event_data(notice)), "اعلان جدید در سامانه")


def messages(notice, ctx) -> list[str]:
    """Read the same notification text as the CRM, after current authorization."""
    if not rows(ctx.binding, ctx).filter(pk=notice.pk).exists() or not allowed(ctx.binding, notice, ctx):
        raise NotFound("اعلان دیگر در دسترس نیست.")
    from plane.app.services import leave_requests
    from plane.app.services.ticket_core import visible_ticket
    from .operations import calendar_zone

    moment = notice.created_at.astimezone(calendar_zone(ctx.workspace))
    lines = [title(notice), display_moment(moment.isoformat())]
    try:
        if notice.entity_identifier and notice.entity_name in {"issue", "workspace_task"} and ctx.can("Issue.View"):
            issue = visible_ticket(ctx.workspace, ctx.user, notice.entity_identifier, ctx)
            lines.append(plain(issue.name, 130))
            if issue.state:
                lines.append("وضعیت فعلی · " + plain(issue.state.name, 50))
        elif notice.entity_identifier and notice.entity_name == "leave_request":
            row = leave_requests.get_request(ctx.workspace, notice.entity_identifier)
            leave_requests.require_view(ctx.user, row, ctx)
            lines.append(f"درخواست {number(row.number)} · {leave_requests.STATUS_TITLES[row.status]}")
    except (NotFound, PermissionDenied):
        # A workflow decision may be visible even when the source is restricted.
        pass
    body = clean_text(NotificationSerializer().get_message_text(notice))
    if not body:
        body = clean_text(notice.title)
    if body and body != lines[0]:
        lines.extend(["", body])
    text = "\n".join(lines)
    # Keep all content accessible without exceeding Bale's message limit.
    pages = []
    while text:
        end = min(2800, len(text))
        if end < len(text):
            boundary = max(text.rfind("\n", 1400, end), text.rfind(" ", 1400, end))
            if boundary > 0:
                end = boundary
        pages.append(text[:end])
        text = text[end:].lstrip("\n ")
    if len(pages) > 1:
        return [f"{part}\n\nصفحه {number(i)} از {number(len(pages))}" for i, part in enumerate(pages, 1)]
    return pages


def message(notice, ctx) -> str:
    return messages(notice, ctx)[0]


def reconcile(batch_size: int, retention_days: int) -> int:
    """Scan committed rows, including all bulk_create producers, and enqueue unseen pairs."""
    now = timezone.now()
    start = now - timedelta(days=retention_days)
    bindings = BaleBinding.objects.filter(
        active=True, notifications=True, workspace__baleworkspace__enabled=True,
    ).select_related("workspace", "account", "user").order_by(F("last_reconciled_at").asc(nulls_first=True), "id")
    pending = []
    # Authorization is rechecked before send so revocation, snooze and switch changes take effect.
    for binding in bindings[:max(20, batch_size)]:
        BaleBinding.objects.filter(pk=binding.pk).update(last_reconciled_at=now)
        if not permitted(binding):
            continue
        existing = BaleOutbox.objects.filter(binding=binding, notification_id=OuterRef("pk"))
        unqueued = Notification.objects.filter(
            workspace=binding.workspace, receiver=binding.user,
            created_at__gte=max(start, binding.notify_from), archived_at__isnull=True,
        ).filter(Q(snoozed_till__isnull=True) | Q(snoozed_till__lte=now)).filter(~Exists(existing))
        pending.extend(
            BaleOutbox(binding=binding, chat_id=binding.account.chat_id, notification_id=item)
            for item in unqueued.order_by("created_at", "id").values_list("id", flat=True)[:batch_size - len(pending)]
        )
        if len(pending) >= batch_size:
            break
    BaleOutbox.objects.bulk_create(pending, ignore_conflicts=True)
    return len(pending)
