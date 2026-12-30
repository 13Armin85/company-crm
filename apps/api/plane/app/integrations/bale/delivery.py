"""Durable reception and delivery. The domain transaction does not perform HTTP."""
from datetime import timedelta
import logging
import re
from random import uniform

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DatabaseError, transaction
from django.db.models import Exists, OuterRef, Q
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException

from plane.db.models import (
    BaleAccount, BaleAudit, BaleBinding, BaleChallenge, BaleConversation, BaleCursor, BaleInbox, BaleOutbox, BaleThrottle,
)
from . import binding, handlers, notifications
from .config import Config, enabled, web_url
from .conversation import HOME, Reply, link_button, shortcut
from .operations import Context
from .presentation import plain
from .provider import BaleClient, BaleError

logger = logging.getLogger(__name__)
STATUS = BaleOutbox.Status
_FORWARDED = {"forward_origin", "forward_from", "forward_from_chat", "forward_sender_name", "forward_date", "via_bot"}
_CALLBACK = re.compile(r"(?:[cx]:[A-Za-z0-9_-]{22}|[ar]:[A-Za-z0-9_-]{8}|n:[1-9][0-9]{0,18})")


def identifier(value) -> bool:
    return type(value) is int and 0 < value < 2**63 - 1


def normalize(update: dict) -> dict:
    callback = update.get("callback_query")
    message = callback.get("message") if isinstance(callback, dict) else update.get("message")
    if not isinstance(message, dict) or _FORWARDED.intersection(message):
        return {}
    chat = message.get("chat")
    actor = (callback if isinstance(callback, dict) else message).get("from")
    if not isinstance(chat, dict) or chat.get("type") != "private" or not isinstance(actor, dict):
        return {}
    if actor.get("is_bot") is True or not identifier(chat.get("id")) or not identifier(actor.get("id")):
        return {}
    envelope = {"chat_id": chat["id"], "sender_id": actor["id"]}
    if isinstance(callback, dict):
        text = callback.get("data")
        callback_id = callback.get("id")
        if not isinstance(text, str) or not isinstance(callback_id, str):
            return {}
        if text.startswith("m:"):
            command = HOME.get(text[2:])
        elif _CALLBACK.fullmatch(text):
            command = {"c": "/confirm", "x": "/cancel", "r": "/calref", "a": "/action", "n": "/pushnotice"}[text[0]] + " " + text[2:]
        else:
            command = None
        return {**envelope, "text": command, "callback_id": plain(callback_id, 128)} if command else {}
    text = message.get("text")
    if not isinstance(text, str):
        return {**envelope, "text": "/help"}
    if len(text) > 3600:
        return {**envelope, "text": "/oversize"}
    command, value = handlers.split_command(text)
    if command.split("@", 1)[0] == "/link":
        raw = value.translate(binding.DIGITS)
        return {
            **envelope, "claim": binding.digest("challenge", raw) if re.fullmatch(r"[0-9]{8}", raw) else "",
            "label": plain(" ".join(str(actor.get(key, "")) for key in ("first_name", "last_name")), 80),
        }
    if command.startswith("/start"):
        value = ""  # Never persist possible credential-like start parameters.
        command = "/start"
    if command.startswith("/"):
        return {**envelope, "text": f"{command} {value}"}
    return {**envelope, "input": text.strip()[:2001]}


@transaction.atomic
def persist(cursor: BaleCursor, updates: list[dict]) -> None:
    rows = []
    offset = cursor.offset
    for update in updates:
        update_id = update.get("update_id")
        if type(update_id) is not int or not 0 <= update_id < 2**63 - 1:
            continue
        if update_id < cursor.offset:
            continue
        update = normalize(update)
        if "input" in update:
            # Ordinary chat text is retained only for an active, scoped form prompt.
            prompt = BaleConversation.objects.filter(
                account__sender_id=update["sender_id"], account__chat_id=update["chat_id"],
                binding__active=True,
                expires_at__gt=timezone.now(), state__form__step__in=handlers.TEXT_STEPS,
            ).values_list("state__form__key", flat=True).first()
            if prompt:
                update["prompt"] = prompt
            else:
                update.pop("input")
        rows.append(BaleInbox(
            update_id=update_id, chat_id=update.get("chat_id"), sender_id=update.get("sender_id"),
            payload=update,
        ))
        offset = max(offset, update_id + 1)
    BaleInbox.objects.bulk_create(rows, ignore_conflicts=True)
    cursor.offset, cursor.last_success_at = offset, timezone.now()
    cursor.save(update_fields=["offset", "last_success_at"])


def _dispatch(row):
    if not row.chat_id or not row.sender_id:
        return None, None
    payload = row.payload
    if "claim" in payload:
        accepted = binding.claim(payload["claim"], row.sender_id, row.chat_id, payload["label"], row.update_id)
        return Reply(
            "کد دریافت شد. اتصال را در سامانه تأیید کنید." if accepted else "کد معتبر نیست یا منقضی شده است.",
            [link_button("باز کردن تنظیمات اتصال", web_url("settings?section=bale"))],
        ), None
    if not binding.rate_allowed("chat-command", str(row.chat_id), 40, 60):
        return Reply("درخواست‌ها زیاد است. کمی بعد دوباره تلاش کنید."), None
    account = BaleAccount.objects.select_for_update().filter(sender_id=row.sender_id, chat_id=row.chat_id).first()
    if not account:
        return handlers.pair_reply(), None
    now = timezone.now()
    account.last_seen_at = now
    account.save(update_fields=["last_seen_at"])
    link = BaleBinding.objects.select_for_update(of=("self",)).select_related("workspace", "user", "account").filter(
        workspace_id=account.active_workspace_id, account=account,
    ).first()
    if link and not binding.permitted(link):
        link = None
    text = payload.get("text", "/help")
    if text == "/oversize":
        return Reply("پیام طولانی است. متن را کوتاه‌تر بفرستید."), link
    if link is None:
        if handlers.split_command(text)[0] in {"/workspace", "/account"} and handlers.account_links(account):
            reply = handlers.dispatch(account, None, text, row.update_id)
            return reply, next(iter(handlers.account_links(account)), None)
        return handlers.pair_reply(), None
    try:
        with transaction.atomic():
            reply = handlers.dispatch(account, link, text, row.update_id,
                                      user_input=payload.get("input"), prompt=payload.get("prompt"))
    except (APIException, Http404, DjangoValidationError) as exc:
        code = getattr(exc, "status_code", 400)
        operation, value = handlers.split_command(text)
        if operation == "/confirm":
            conversation = BaleConversation.objects.filter(binding=link).first()
            pending = (conversation.state.get("pending") or {}) if conversation else {}
            if conversation and pending.get("key") == value:
                # Retire the attempted token but keep explicitly staged edits for review.
                conversation.state.pop("pending", None)
                conversation.save(update_fields=["state"])
        binding.audit(link.workspace, link.user, "command.rejected", update_id=row.update_id, outcome=str(code))
        # Never echo raw errors with names, record values or an HTTP URL.
        message = {
            403: "اجازهٔ انجام این عملیات را ندارید.",
            404: "مورد یا تأیید در دسترس نیست؛ فهرست را دوباره باز کنید.",
            409: "رکورد هم‌زمان تغییر کرده است؛ اطلاعات را دوباره مرور کنید.",
        }.get(code, "این ورودی پذیرفته نشد. زمان و مقادیر انتخابی را بررسی کنید.")
        return Reply(message, [[shortcut("🏠 منوی اصلی"), shortcut("راهنما", "help")]]), link
    return reply, link


@transaction.atomic
def process(row_id: int):
    row = BaleInbox.objects.select_for_update().get(pk=row_id)
    if row.processed_at is not None:
        return
    reply, link = _dispatch(row)
    if reply:
        body = {"text": reply.text, "buttons": reply.buttons, "callback": row.payload.get("callback_id")}
        BaleOutbox.objects.create(inbox=row, binding=link, chat_id=row.chat_id, body=body, contains_details=reply.details)
    row.processed_at, row.payload = timezone.now(), {}
    row.save(update_fields=["processed_at", "payload"])


def _process_pending(config: Config) -> int:
    now = timezone.now()
    earlier = BaleInbox.objects.filter(
        chat_id=OuterRef("chat_id"), processed_at__isnull=True, update_id__lt=OuterRef("update_id")
    )
    ids = BaleInbox.objects.filter(processed_at__isnull=True, next_attempt_at__lte=now).filter(
        Q(chat_id__isnull=True) | ~Exists(earlier)
    ).order_by("update_id").values_list("id", flat=True)[:config.batch_size]
    processed = 0
    for row_id in list(ids):
        try:
            process(row_id)
            processed += 1
        except DatabaseError:
            raise
        except Exception:
            # An unexpected handler error cannot acknowledge a domain write or block unrelated chats.
            row = BaleInbox.objects.get(pk=row_id)
            row.attempts += 1
            row.last_error = "internal"
            row.next_attempt_at = now + timedelta(seconds=min(300, 2 ** row.attempts))
            if row.attempts >= config.retry_limit:
                row.payload = {}
                row.processed_at = now
                row.last_error = "quarantined"
            row.save(update_fields=["attempts", "last_error", "next_attempt_at", "payload", "processed_at"])
            logger.warning("bale_update_failed update_id=%d attempt=%d", row.update_id, row.attempts)
    return processed


def finish(delivery, status, *, receipt=None, error=""):
    delivery.status = status
    delivery.receipt = receipt
    delivery.last_error = error
    delivery.finished_at = timezone.now()
    delivery.body = {}
    delivery.save(update_fields=["status", "receipt", "last_error", "finished_at", "body"])


def deliver(config: Config, provider: BaleClient) -> int:
    now = timezone.now()
    if BaleCursor.objects.filter(pk="bale", delivery_paused_until__gt=now).exists():
        return 0
    rows = BaleOutbox.objects.filter(status=STATUS.PENDING, next_attempt_at__lte=now).select_related(
        "binding__account", "binding__workspace", "binding__user", "notification"
    ).order_by("next_attempt_at", "id")[:config.batch_size]
    sent = 0
    for delivery in rows:
        if not enabled():
            break
        link = delivery.binding
        if link and (not binding.permitted(link) or link.account.chat_id != delivery.chat_id):
            finish(delivery, STATUS.SKIPPED, error="revoked")
            continue
        if delivery.contains_details and (not link or not Context(link).details):
            finish(delivery, STATUS.SKIPPED, error="content_policy")
            continue
        notification = delivery.notification
        body = delivery.body
        if notification:
            if not link or not link.notifications or notification.created_at < link.notify_from or notification.archived_at:
                finish(delivery, STATUS.SKIPPED, error="preference")
                continue
            if notification.snoozed_till and notification.snoozed_till > now:
                delivery.next_attempt_at = notification.snoozed_till
                delivery.save(update_fields=["next_attempt_at"])
                continue
            ctx = Context(link)
            if not notifications.rows(link, ctx).filter(pk=notification.pk).exists() or not notifications.allowed(link, notification, ctx):
                finish(delivery, STATUS.SKIPPED, error="not_visible")
                continue
            body = {
                "text": "🔔 " + notifications.message(notification, ctx),
                "buttons": [[{"text": "مشاهدهٔ اعلان", "callback_data": f"n:{delivery.pk}"},
                             shortcut("همهٔ اعلان‌ها", "notices")],
                            link_button("باز کردن در سامانه", notifications.destination(notification, details=ctx.details))],
            }
        elif delivery.created_at < now - timedelta(minutes=20):
            finish(delivery, STATUS.SKIPPED, error="expired_reply")
            continue
        try:
            receipt = provider.send(delivery.chat_id, body["text"], body.get("buttons"))
        except BaleError as exc:
            delivery.attempts += 1
            if (exc.permanent and exc.code != 401) or delivery.attempts >= config.retry_limit:
                finish(delivery, STATUS.DEAD, error=f"provider_{exc.code}")
                delivery.save(update_fields=["attempts"])
                continue
            delivery.last_error = f"provider_{exc.code}"
            delay = max(exc.retry_after, min(3600, 5 * 2 ** delivery.attempts) + uniform(0, 4))
            delivery.next_attempt_at = now + timedelta(seconds=delay)
            delivery.save(update_fields=["last_error", "next_attempt_at", "attempts"])
            if exc.code in {0, 401, 429} or exc.code >= 500:
                pause = exc.retry_after if exc.code == 429 and exc.retry_after else min(delay, 120)
                BaleCursor.objects.filter(pk="bale").update(delivery_paused_until=now + timedelta(seconds=pause))
                return sent
            continue
        finish(delivery, STATUS.DELIVERED, receipt=receipt)
        sent += 1
        if body.get("callback"):
            try:
                provider.answer(body["callback"])
            except BaleError:
                # The operation and its reply are already durable.
                pass
    return sent


def sweep(config):
    now = timezone.now()
    cutoff = now - timedelta(days=config.retention_days)
    BaleChallenge.objects.filter(expires_at__lte=now).delete()
    BaleConversation.objects.filter(expires_at__lte=now).delete()
    BaleThrottle.objects.filter(expires_at__lte=now).delete()
    BaleAudit.objects.filter(created_at__lt=cutoff).delete()
    BaleInbox.objects.filter(processed_at__lt=cutoff).delete()
    BaleInbox.objects.filter(processed_at__isnull=True, queued_at__lt=now - timedelta(minutes=20)).update(
        processed_at=now, payload={}, last_error="expired_update",
    )
    BaleOutbox.objects.filter(created_at__lt=cutoff).delete()


def tick(config, provider, cursor, *, ensure_leader, idle=True):
    ensure_leader()
    notifications.reconcile(config.batch_size, config.retention_days)
    processed = _process_pending(config)
    delivered = deliver(config, provider)
    wait = config.poll_seconds if idle and (processed + delivered) < config.batch_size else 1
    updates = provider.updates(cursor.offset, wait)
    ensure_leader()
    persist(cursor, updates)
    return len(updates), processed, delivered
