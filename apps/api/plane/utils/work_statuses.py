"""One ordered status catalog for project and standalone work."""

WORK_STATUSES = (
    ("todo", "باز", "unstarted"),
    ("queued", "در صف انجام", "backlog"),
    ("review", "در دست بررسی", "started"),
    ("analysis", "در انتظار تحلیل", "backlog"),
    ("in_progress", "در حال انجام", "started"),
    ("done", "انجام شده", "completed"),
    ("merged", "مرج شده", "completed"),
    ("testing", "درخواست تست", "started"),
    ("test_failed", "تست شده با خطا", "started"),
    ("test_passed", "تایید تست", "completed"),
    ("initial_review", "بررسی اولیه", "started"),
    ("not_bug", "عدم اشکال نرم افزار", "completed"),
    ("blocked", "منتظر جواب", "started"),
    ("duplicate", "تکراری", "cancelled"),
    ("impossible", "غیرقابل انجام", "cancelled"),
    ("closed", "بسته", "completed"),
)

STATUS_CATEGORIES = {
    code: "done" if group in {"completed", "cancelled"} else "in_progress" if group == "started" else "todo"
    for code, _, group in WORK_STATUSES
}

STATE_SEMANTICS = (*WORK_STATUSES, ("awaiting_customer", "منتظر مشتری", "triage"))
STATUS_GROUPS = {code: group for code, _, group in STATE_SEMANTICS}


def known_status_code(value):
    """Normalize legacy input once; never infer a precise status from a broad group."""
    normalized = " ".join(str(value or "").replace("\u200c", " ").split()).casefold()
    aliases = {"to do": "todo", "to-do": "todo", "in progress": "in_progress", "in-progress": "in_progress"}
    aliases.update({
        "در حال تست": "testing",
        "تست شده نهایی": "test_passed",
        "عدم اشکال برنامه": "not_bug",
        "غیر قابل انجام": "impossible",
    })
    if normalized in aliases:
        return aliases[normalized]
    for code, title, _ in STATE_SEMANTICS:
        if normalized in {code, " ".join(title.replace("\u200c", " ").split()).casefold()}:
            return code
    return None


def state_status_code(state):
    """Stable business meaning. Custom, unmapped states retain their own identity."""
    return getattr(state, "semantic_code", None) if state is not None else None


def canonical_status(name, group=""):
    """Legacy input normalization; custom states keep their original identity."""
    return known_status_code(name) or name
