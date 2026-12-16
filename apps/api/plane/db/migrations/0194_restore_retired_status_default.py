"""Carry a retired duplicate's default flag to its active canonical status."""

from django.db import migrations


# Keep migration facts independent of future application status changes.
TITLES = {
    "باز": "todo",
    "در صف انجام": "queued",
    "در دست بررسی": "review",
    "در انتظار تحلیل": "analysis",
    "در حال انجام": "in_progress",
    "انجام شده": "done",
    "در حال تست": "testing",
    "تست شده با خطا": "test_failed",
    "تست شده نهایی": "test_passed",
    "عدم اشکال برنامه": "not_bug",
    "عدم اشکال نرم افزار": "not_bug",
    "منتظر جواب": "blocked",
    "تکراری": "duplicate",
    "غیر قابل انجام": "impossible",
    "بسته": "closed",
}


def repair(apps, schema_editor):
    Value = apps.get_model("db", "LookupValue")
    for old in Value.objects.filter(
        category__code="task-status", is_default=True, is_active=False, deleted_at__isnull=True
    ).iterator():
        code = TITLES.get(" ".join(old.title.replace("\u200c", " ").split()))
        target = (
            Value.objects.filter(
                category_id=old.category_id, code=code, is_active=True, deleted_at__isnull=True
            ).first()
            if code
            else None
        )
        if target is not None:
            # Clear first: the existing per-category unique default constraint remains enforced.
            Value.objects.filter(pk=old.pk).update(is_default=False)
            Value.objects.filter(pk=target.pk).update(is_default=True)


class Migration(migrations.Migration):
    dependencies = [("db", "0193_shared_calendar_activation_date")]
    operations = [migrations.RunPython(repair, migrations.RunPython.noop)]
