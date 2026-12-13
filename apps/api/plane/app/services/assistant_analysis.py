"""Compose ticket rankings from independent concepts in a Persian sentence."""

import re


DIMENSIONS = {
    "person": r"افرادی?|نفراتی?|اشخاصی?|همکارانی?|کارمندانی?|کارکنانی?|اعضا|آدم ها|چه کسی|چه کسانی|چه نفراتی|کی|کیا|نفر",
    "project": r"پروژه ها|پروژه های|به تفکیک پروژه",
    "priority": r"اولویت ها|اولویت های|به تفکیک اولویت",
    "category": r"وضعیت ها|وضعیت های|به تفکیک وضعیت",
    "issue_type": r"انواع (?:تیکت|کار)|نوع های (?:تیکت|کار)|به تفکیک نوع",
}
MEASURES = {
    "completed": r"(?:به (?:پایان|اتمام) رساند|تمام کرد|تموم کرد|انجام داد|تکمیل کرد)(?:ند|ن|ه اند|ه ان|ه|ه است)?|(?:انجام|تمام|تموم|تکمیل|پایان) شده(?: اند| ان)?|پایان یافته",
    "closed": r"بسته(?: شده(?: اند| ان)?)?|بست(?:ه اند|ند|ن)|بسته کرد(?:ند|ن)",
    "created": r"(?:ثبت کرد|ایجاد کرد|ساخت)(?:ند|ن|ه اند|ه ان|ه)?|(?:ثبت|ایجاد|ساخته) شده|جدید",
    "overdue": r"دیرکرده|عقب افتاده(?: اند| ان)?|به تعویق افتاده|معوق(?:ه)?|تاخیری|دیرکرد",
    "in_progress": r"در حال انجام|درحال انجام",
    "open": r"باز|ناتمام|انجام نشده",
}
ORDER = {
    "desc": r"از بیشترین به کمترین|از زیاد به کم|بیشترین|بیشتر تعداد|بالاترین|نزولی|برتر|اول",
    "asc": r"از کمترین به بیشترین|از کم به زیاد|کمترین|کمتر تعداد|پایین ترین|صعودی|آخر",
}
RANK = r"رتبه\s*بندی|رده\s*بندی|مرتب|مقایسه|رتبه|رده"
TICKET = r"(?:تیکت|کار|تسک|وظیفه)(?: ?(?:ها|های|هایی))?|کارای|تیکتای"
WORDS = frozenset(
    "کدام کدوم چه که را رو ها های هایی از تا بر اساس طبق ترتیب به برای در با بیش از تعداد شمار تا "
    "نشان نشون نمایش بده بیاور بیار بگو بهم برام کن کنید میخوام میخواهم لطفا لطفاً فقط همه بیشتر کمتر "
    "هستند هستن است هست دارن دارند داشته اند ان کرده آیا کارنامه راجع مربوط به مورد چندتا چند تا "
    "لیست فهرست گزارش جدول خروجی بشن شوند شدن بشه شده گیرنده مسئول های براساس هر کنن میتونی مرتبشون "
    "بدهید بیارید بگویید لطف بکن بکنید توی تو نسبت نتیجه بگم می خواهم هستن بودن بودند بین میان دارای".split()
)
SPOKEN_NUMBERS = {
    "یک": 1, "دو": 2, "سه": 3, "چهار": 4, "پنج": 5, "شش": 6,
    "هفت": 7, "هشت": 8, "نه": 9, "ده": 10, "بیست": 20, "سی": 30,
}


def validate_rank(spec):
    from .assistant_query import QueryError

    if (
        spec.dimension not in DIMENSIONS or spec.measure not in {*MEASURES, "total"}
        or spec.order not in ORDER or type(spec.limit) is not int or not 0 <= spec.limit <= 100
        or spec.group or spec.category or spec.ticket or spec.keyword or spec.entity
        or (spec.person and spec.dimension != "person")
    ):
        raise QueryError("معیار رتبه‌بندی یا یکی از شرط‌های آن معتبر نیست.")


def _pattern(phrase):
    return rf"(?<!\w)(?:{phrase})(?!\w)"


def _remove(text, phrase):
    remainder, count = re.subn(_pattern(phrase), " ", text)
    return " ".join(remainder.split()), bool(count)


def normalize_quantities(text):
    numbers = "|".join(SPOKEN_NUMBERS)
    return re.sub(
        _pattern(rf"({numbers})(?=\s+(?:روز (?:اخیر|گذشته)|نفر|مورد|ردیف|پروژه|اول|آخر)(?!\w))"),
        lambda match: str(SPOKEN_NUMBERS[match[1]]),
        text,
    )


def ranking(text, *, scope, period, priority, project, person, ticket, keyword, entity, group):
    from .assistant_query import QueryError, QuerySpec

    directions = {
        "از بیشترین به کمترین": "desc", "از بیشترین تا کمترین": "desc",
        "از کمترین به بیشترین": "asc", "از کمترین تا بیشترین": "asc",
    }
    direction = next((order for phrase, order in directions.items() if phrase in text), None)
    for phrase in directions:
        text, _ = _remove(text, phrase)
    ordering = {direction} if direction else {key for key, pattern in ORDER.items() if re.search(_pattern(pattern), text)}
    explicit = re.search(_pattern(RANK), text)
    if not ordering and not explicit:
        return None
    has_ticket = re.search(_pattern(TICKET), text)
    # A limit is an independent quantity, not a date or ticket number.
    limit = re.search(_pattern(r"([0-9]{1,3})\s*(?:نفر|مورد|ردیف|پروژه|اول|آخر)"), text)
    dimensions = {key for key, pattern in DIMENSIONS.items() if re.search(_pattern(pattern), text)}
    if group in {"priority", "category", "project", "kind"}:
        dimensions.add("issue_type" if group == "kind" else group)
    if not dimensions and limit and "نفر" in limit[0]:
        dimensions.add("person")
    if not dimensions and scope in {"all", "team"}:
        dimensions.add("person")
    if not has_ticket or not dimensions:
        if explicit and has_ticket:
            raise QueryError("مشخص کنید رتبه‌بندی بر اساس افراد، پروژه‌ها، نوع تیکت، اولویت یا وضعیت باشد.")
        return None
    if any((ticket, keyword, entity)) or group == "day" or len(dimensions) != 1 or len(ordering) > 1:
        raise QueryError("برای رتبه‌بندی یک معیار و یک جهت مرتب‌سازی مشخص کنید.")

    if limit:
        text = f"{text[:limit.start()]} {text[limit.end():]}"
    dimension = next(iter(dimensions))
    for pattern in (*ORDER.values(), RANK, DIMENSIONS[dimension]):
        text, _ = _remove(text, pattern)
    if dimension == "person":
        text, _ = _remove(text, r"(?:نفرات|افراد|همکاران|کارکنان|اعضای) (?:سازمان|شرکت)|سازمان|شرکت")
    measures = []
    for key, pattern in MEASURES.items():
        text, matched = _remove(text, pattern)
        if matched:
            measures.append(key)
    text, _ = _remove(text, TICKET)
    if len(measures) > 1:
        raise QueryError("برای هر رتبه‌بندی یک معیار شمارش انتخاب کنید.")
    if set(text.split()) - WORDS:
        raise QueryError("بخشی از شرط رتبه‌بندی مشخص نیست. نام پروژه را بعد از «پروژه» بنویسید یا معیار را روشن‌تر کنید.")
    count = int(limit[1]) if limit else 0
    if limit and not 1 <= count <= 100:
        raise QueryError("تعداد نتایج رتبه‌بندی باید بین ۱ تا ۱۰۰ باشد.")
    spec = QuerySpec(
        "tickets.ranking", scope=scope or "auto", period=period, priority=priority,
        project=project, person=person, dimension=dimension, measure=measures[0] if measures else "total",
        order=next(iter(ordering), "desc"), limit=count,
    )
    validate_rank(spec)
    return spec


def ticket_question(text, **filters):
    """Understand list/count requests that describe work without a catalog phrase."""
    from .assistant_query import QuerySpec

    remainder, has_ticket = _remove(text, TICKET)
    if not has_ticket or not remainder:
        return None
    requested_count = bool(re.search(_pattern(r"چند|چندتا|تعداد|شمار"), remainder))
    requested_list = bool(re.search(_pattern(r"لیست|فهرست|کدام|کدوم|نشون بده|نشان بده|بیار|نمایش بده"), remainder))
    if not requested_count and not requested_list:
        return None
    measures = []
    for key, pattern in MEASURES.items():
        remainder, matched = _remove(remainder, pattern)
        if matched:
            measures.append(key)
    if len(measures) > 1 or set(remainder.split()) - WORDS:
        return None
    measure = measures[0] if measures else "total"
    intent, category = {
        "completed": ("tickets.completed", ""),
        "closed": ("tickets.completed", ""),
        "created": ("tickets.created", ""),
        "overdue": ("tickets.overdue", ""),
        "in_progress": ("tickets.count" if requested_count else "tickets.list", "in_progress"),
        "open": ("tickets.count" if requested_count else "tickets.list", "!done"),
        "total": ("tickets.count" if requested_count else "tickets.list", ""),
    }[measure]
    return QuerySpec(intent, category=category, **filters)
