"""One ordered status catalog for project and standalone work."""

WORK_STATUSES = (
    ("todo", "باز", "unstarted"),
    ("queued", "در صف انجام", "backlog"),
    ("review", "در دست بررسی", "started"),
    ("analysis", "در انتظار تحلیل", "backlog"),
    ("in_progress", "در حال انجام", "started"),
    ("done", "انجام شده", "completed"),
    ("testing", "در حال تست", "started"),
    ("test_failed", "تست شده با خطا", "started"),
    ("test_passed", "تست شده نهایی", "completed"),
    ("not_bug", "عدم اشکال برنامه", "completed"),
    ("blocked", "منتظر جواب", "started"),
    ("duplicate", "تکراری", "cancelled"),
    ("impossible", "غیر قابل انجام", "cancelled"),
    ("closed", "بسته", "completed"),
)

STATUS_CATEGORIES = {
    code: "done" if group in {"completed", "cancelled"} else "in_progress" if group == "started" else "todo"
    for code, _, group in WORK_STATUSES
}
