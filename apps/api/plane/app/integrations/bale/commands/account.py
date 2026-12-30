"""Bale account commands using the existing CRM services."""

from rest_framework.exceptions import PermissionDenied
from plane.db.models import BaleBinding
from ..binding import permitted
from ..config import web_url
from ..conversation import Reply, link_button
from ..interface import screen
from ..presentation import plain


MENU = "همکار | میز کار\nبخش موردنظر را انتخاب کنید."


HELP = (
    "🔔 برای دریافت پیام‌های تازه، از بخش اعلان‌ها ارسال خودکار را فعال کنید.\n"
    "📅 در تقویم یک روز را انتخاب کنید تا برنامه و رویدادهایش را ببینید.\n"
    "🌿 برای درخواست مرخصی، نوع و زمان را انتخاب و پیش‌نویس را ذخیره کنید. "
    "با دکمهٔ تکمیل و امضا، درخواست را در سامانه برای تأیید بفرستید.\n"
    "برای باز کردن سامانه به شبکهٔ شرکت وصل شوید."
)


PAIR = (
    "🔗 اتصال به حساب سازمانی\n"
    "۱. در تنظیمات سامانه روی «دریافت کد اتصال» بزنید.\n"
    "۲. دستور حاوی کد را بفرستید. برای این کار، دکمهٔ کپی را بزنید و متن را در همین گفت‌وگوی خصوصی قرار دهید.\n"
    "۳. حساب خود را در سامانه بررسی و اتصال را تأیید کنید."
)


_ALIASES = {
    "منو": "/menu",
    "راهنما": "/help",
    "لغو": "/cancel",
    "برگشت": "/back",
    "اعلان‌ها": "/notifications",
    "کارهای امروز": "/today",
    "تقویم من": "/calendar",
    "ثبت رویداد": "/event",
    "گزارش کار روزانه": "/report",
    "درخواست مرخصی": "/leave",
    "تنظیمات": "/account",
}


def split_command(text):
    line = text.strip()
    line = _ALIASES.get(line, line)
    command, _, payload = line.partition(" ")
    return command.lower(), payload.strip()


def account_links(account):
    return [
        link
        for link in BaleBinding.objects.filter(account=account)
        .select_related("workspace", "user", "account")
        .order_by("workspace__slug")
        if permitted(link)
    ]


def pair_reply():
    return Reply(PAIR, [link_button("اتصال حساب در سامانه", web_url("settings?section=bale"))])


def choose_workspace(account, value, chat=None):
    links = account_links(account)
    if value:
        selected = next((link for link in links if link.workspace.slug == value), None)
        if selected is None:
            raise PermissionDenied("فضای کاری متصل و فعال پیدا نشد.")
        account.active_workspace = selected.workspace
        account.save(update_fields=["active_workspace"])
        return screen("فضای کاری فعال شد.")
    if not links:
        return pair_reply()
    rows = []
    for link in links[:15]:
        label = plain(link.workspace.name, 55)
        if link.workspace_id == account.active_workspace_id:
            label = "✓ " + label
        rows.append([chat.action(label, f"/workspace {link.workspace.slug}")] if chat else [])
    text = "⚙️ حساب و فضای کاری\nفضای کاری موردنظر را انتخاب کنید."
    if not chat:
        text += "\n" + "\n".join(
            f"/workspace {link.workspace.slug} · {plain(link.workspace.name, 55)}" for link in links[:15]
        )
    rows.append(link_button("تنظیم اتصال و اعلان‌ها", web_url("settings?section=bale")))
    return screen(text, rows)
