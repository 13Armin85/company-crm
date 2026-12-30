"""Bounded text rendering and date input for the Persian Bale conversation."""
from datetime import date, datetime, timedelta
import re
import unicodedata

from rest_framework.exceptions import ValidationError

from plane.app.services.entity_view_export import jalali
from .binding import DIGITS

PERSIAN = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def plain(value, limit=200) -> str:
    text = " ".join(
        "".join(char for char in line if unicodedata.category(char)[0] != "C")
        for line in str(value or "").splitlines()
    )
    return text.strip()[:limit]


def parse_date(value: str) -> date:
    normalized = value.strip().translate(DIGITS)
    # Slash separates a Solar Hijri date and dash separates ISO Gregorian.
    match = re.fullmatch(r"(\d{4})/(\d{1,2})/(\d{1,2})", normalized)
    try:
        if not match:
            result = date.fromisoformat(normalized)
            if not 1900 <= result.year <= 2200:
                raise ValueError
            return result
        year, month, day = map(int, match.groups())
        target = f"{year:04}/{month:02}/{day:02}"
        if not 1278 <= year <= 1578 or not 1 <= month <= 12 or not 1 <= day <= 31:
            raise ValueError
        # Search the small Gregorian interval using CRM's existing converter as the authority.
        low = date(year + 621, 1, 1)
        high = low.replace(year=low.year + 1, month=5)
        while low <= high:
            middle = low + (high - low) // 2
            current = jalali(middle)
            if current == target:
                return middle
            if current < target:
                low = middle + timedelta(days=1)
            else:
                high = middle - timedelta(days=1)
    except (ValueError, OverflowError):
        pass
    raise ValidationError("تاریخ معتبر شمسی مانند ۱۴۰۵/۱۰/۰۹ یا تاریخ میلادی ISO وارد کنید.")


def display_date(value) -> str:
    return jalali(value).translate(PERSIAN) if value else "—"


def parse_clock(value: str) -> str:
    value = value.strip().translate(DIGITS)
    try:
        return datetime.strptime(value, "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValidationError("ساعت را مانند ۰۹:۳۰ وارد کنید.") from None


def display_moment(value: str, all_day=False) -> str:
    moment = datetime.fromisoformat(value)
    suffix = "" if all_day else " " + moment.strftime("%H:%M").translate(PERSIAN)
    return display_date(moment.date()) + suffix


def number(value: int | str) -> str:
    return str(value).translate(PERSIAN)
