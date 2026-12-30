"""Workspace-scoped, browser-confirmed proof of control of a private Bale chat."""
import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, Throttled, ValidationError

from plane.app.services.access_control import has_permission
from plane.db.models import (
    BaleAccount, BaleAudit, BaleBinding, BaleChallenge, BaleConversation, BaleThrottle, BaleWorkspace,
    WorkspaceMember,
)
from .config import enabled

DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def digest(namespace: str, value: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode(), f"bale:{namespace}:{value}".encode(), hashlib.sha256
    ).hexdigest()


def audit(workspace, actor, action, *, record_id="", update_id=None, outcome="ok"):
    BaleAudit.objects.create(
        workspace=workspace, actor=actor, action=action, record_id=str(record_id or ""),
        update_id=update_id, outcome=outcome,
    )


@transaction.atomic
def rate_allowed(scope: str, key: str, limit: int, seconds: int) -> bool:
    now = timezone.now()
    bucket = int(now.timestamp()) // seconds
    row, _ = BaleThrottle.objects.select_for_update().get_or_create(
        key=digest(scope, f"{key}:{bucket}"), defaults={"expires_at": now + timedelta(seconds=seconds)}
    )
    if row.count >= limit:
        return False
    row.count += 1
    row.save(update_fields=["count"])
    return True


def workspace_config(workspace):
    return BaleWorkspace.objects.filter(workspace=workspace, enabled=True).first() if enabled() else None


def can_connect(actor, workspace, request=None):
    return bool(
        actor.is_active and not actor.is_bot
        and WorkspaceMember.objects.filter(workspace=workspace, member=actor, is_active=True).exists()
        and has_permission(actor, workspace, "Bale.Connect", request=request)
    )


def require_connect(actor, workspace, request=None):
    if not workspace_config(workspace) or not can_connect(actor, workspace, request):
        raise PermissionDenied("اتصال بله برای حساب یا فضای کاری شما فعال نیست.")


def create_challenge(actor, workspace, request):
    require_connect(actor, workspace, request)
    ip = request.META.get("REMOTE_ADDR", "")
    if not rate_allowed("issue-user", str(actor.pk), 5, 300) or not rate_allowed("issue-peer", ip, 100, 300):
        raise Throttled(wait=300)
    code = str(10000000 + secrets.randbelow(90000000))
    expires = timezone.now() + timedelta(minutes=5)
    BaleChallenge.objects.update_or_create(
        user=actor, workspace=workspace,
        defaults={"digest": digest("challenge", code), "expires_at": expires, "sender_id": None, "chat_id": None, "label": ""},
    )
    audit(workspace, actor, "challenge.issued")
    return code, expires


@transaction.atomic
def claim(code_digest: str, sender_id: int, chat_id: int, label: str, update_id: int) -> bool:
    if not rate_allowed("claim-chat", str(chat_id), 5, 300) or not rate_allowed("claim-global", "all", 120, 300):
        return False
    row = BaleChallenge.objects.select_for_update(of=("self",)).select_related("user", "workspace").filter(
        digest=code_digest, expires_at__gt=timezone.now(), sender_id__isnull=True,
    ).first()
    if not row or not workspace_config(row.workspace) or not can_connect(row.user, row.workspace):
        return False
    existing = BaleAccount.objects.filter(Q(sender_id=sender_id) | Q(chat_id=chat_id)).exclude(
        sender_id=sender_id, chat_id=chat_id, user_id=row.user_id,
    ).exists()
    if existing:
        return False
    row.sender_id, row.chat_id, row.label = sender_id, chat_id, label
    row.save(update_fields=["sender_id", "chat_id", "label"])
    audit(row.workspace, row.user, "challenge.claimed", update_id=update_id)
    return True


@transaction.atomic
def confirm(actor, workspace, request):
    require_connect(actor, workspace, request)
    row = BaleChallenge.objects.select_for_update().filter(
        user=actor, workspace=workspace, expires_at__gt=timezone.now(), sender_id__isnull=False
    ).first()
    if not row:
        raise ValidationError("درخواست اتصال تأییدپذیر پیدا نشد؛ کد تازه بگیرید.")
    try:
        with transaction.atomic():
            account, _ = BaleAccount.objects.select_for_update().get_or_create(
                sender_id=row.sender_id, defaults={"chat_id": row.chat_id, "user": actor},
            )
    except IntegrityError:
        raise ValidationError("این حساب بله قبلاً به حساب دیگری مرتبط شده است.") from None
    if account.user_id != actor.pk or account.chat_id != row.chat_id:
        raise ValidationError("این حساب بله قبلاً به حساب دیگری مرتبط شده است.")
    now = timezone.now()
    previous = BaleBinding.objects.filter(user=actor, workspace=workspace).first()
    if previous:
        BaleConversation.objects.filter(binding=previous).delete()
        previous.delete()  # Retire pending receipts for the previous generation of the link.
    link = BaleBinding.objects.create(
        user=actor, workspace=workspace, account=account, linked_at=now, notify_from=now
    )
    account.active_workspace = workspace
    account.save(update_fields=["active_workspace"])
    row.delete()
    audit(workspace, actor, "binding.confirmed", record_id=link.pk)
    return link


def permitted(binding, request=None):
    return (
        binding.active and binding.account.user_id == binding.user_id
        and workspace_config(binding.workspace) is not None
        and can_connect(binding.user, binding.workspace, request)
    )


@transaction.atomic
def settings_change(workspace, actor, request):
    data = request.data
    action = data.get("action")
    if action in {"pause", "resume", "disconnect", "notifications"}:
        link = BaleBinding.objects.select_for_update().filter(workspace=workspace, user=actor).first()
        if action == "disconnect":
            if link:
                link.delete()
                audit(workspace, actor, "binding.revoked")
            BaleChallenge.objects.filter(workspace=workspace, user=actor).delete()
            return
        if not link:
            raise ValidationError("ابتدا حساب بله را متصل کنید.")
        if action in {"resume", "notifications"}:
            require_connect(actor, workspace, request)
        if action == "notifications":
            value = data.get("value")
            if type(value) is not bool:
                raise ValidationError("تنظیم اعلان باید روشن یا خاموش باشد.")
            if value and not link.notifications:
                link.notify_from = timezone.now()
            link.notifications = value
        else:
            link.active = action == "resume"
            if link.active:
                link.notify_from = timezone.now()
            else:
                BaleConversation.objects.filter(binding=link).delete()
        link.save(update_fields=["active", "notifications", "notify_from"])
        audit(workspace, actor, f"binding.{action}", record_id=link.pk)
        return
    raise ValidationError("عملیات اتصال معتبر نیست.")
