"""Short-lived references and explicit confirmation of sensitive operations."""
from dataclasses import dataclass, field
from datetime import timedelta
import re
import secrets

from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from plane.db.models import BaleConversation
from .binding import DIGITS


HOME = {
    "teamtasks": "/today all | | 1 | all", "teamreports": "/teamreports",
    "home": "/menu", "notices": "/notifications", "today": "/today", "calendar": "/calendar month",
    "events": "/calendar week", "event": "/event", "leave": "/leave", "report": "/report",
    "account": "/account", "help": "/help",
}


def shortcut(label, target="home"):
    return {"text": label, "callback_data": f"m:{target}"}


def link_button(label, url):
    return [{"text": label, "url": url}] if url else []


@dataclass
class Reply:
    text: str
    buttons: list[list[dict]] = field(default_factory=list)
    details: bool = False


def parts(value, count, *, minimum=0):
    values = [item.strip() for item in value.split("|", count - 1)]
    if len(values) < minimum or any(not item for item in values[:minimum]):
        raise ValidationError("ورودی را طبق راهنمای بازو با | جدا کنید.")
    return (values + [""] * count)[:count]


def index(value, *, high=100):
    raw = str(value).strip().translate(DIGITS)
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 5 or not 1 <= int(raw) <= high:
        raise ValidationError("شمارهٔ مورد یا صفحه معتبر نیست.")
    return int(raw)


class Conversation:
    def __init__(self, ctx):
        now = timezone.now()
        self.row, _ = BaleConversation.objects.get_or_create(
            account=ctx.binding.account, defaults={"binding": ctx.binding, "expires_at": now + timedelta(minutes=15)}
        )
        if self.row.binding_id != ctx.binding.pk or self.row.expires_at <= now:
            self.row.state = {}
            self.row.binding = ctx.binding
        self.state = self.row.state

    def save(self):
        self.row.expires_at = timezone.now() + timedelta(minutes=15)
        self.row.save(update_fields=["binding", "state", "expires_at"])

    def reference(self, kind, value):
        refs = self.state.setdefault("refs", {})
        # PostgreSQL JSONB sorts object keys, so dict order cannot represent age.
        # Keep issuance order in an array to retire old buttons, never new ones.
        order = [key for key in self.state.get("ref_order", []) if key in refs]
        known = set(order)
        order.extend(key for key in refs if key not in known)
        if len(refs) >= 120:
            refs.pop(order.pop(0))
        label = secrets.token_urlsafe(6)
        refs[label] = {"kind": kind, "value": value}
        order.append(label)
        self.state["ref_order"] = order
        return label

    def resolve(self, kind, label):
        reference = self.state.get("refs", {}).get(label)
        if not reference or reference["kind"] != kind:
            raise NotFound("این گزینه منقضی شده است. فهرست را دوباره باز کنید.")
        return reference["value"]

    def action(self, label, command):
        return {"text": label, "callback_data": f"a:{self.reference('action', command)}"}

    def prepare(self, operation, data, text, *, details=False, label="تأیید و ثبت"):
        key = secrets.token_urlsafe(16)
        self.state["pending"] = {
            "operation": operation, "data": data, "key": key,
            "expires_at": (timezone.now() + timedelta(minutes=5)).isoformat(),
        }
        return Reply(
            text,
            [[{"text": label, "callback_data": f"c:{key}"}, {"text": "لغو", "callback_data": f"x:{key}"}]],
            details,
        )

    def pending(self, key):
        record = self.state.get("pending")
        if (
            not record or not re.fullmatch(r"[A-Za-z0-9_-]{22}", key) or not secrets.compare_digest(record["key"], key)
            or record["expires_at"] <= timezone.now().isoformat()
        ):
            raise NotFound("این تأیید معتبر نیست یا منقضی شده است.")
        self.state.pop("pending")
        return record
