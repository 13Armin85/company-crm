"""Preserve state identity, group, order and audit data on existing tickets."""

from django.db import migrations, models
from django.utils.text import slugify

RENAMES = {
    "testing": ("در حال تست", "درخواست تست"),
    "test_passed": ("تست شده نهایی", "تایید تست"),
    "not_bug": ("عدم اشکال برنامه", "عدم اشکال نرم افزار"),
    "impossible": ("غیر قابل انجام", "غیرقابل انجام"),
}
TITLE = "بررسی اولیه"
COLOR = "#6366f1"


def update_catalog(apps, schema_editor):
    alias = schema_editor.connection.alias
    State = apps.get_model("db", "State")
    states = State._base_manager.using(alias).filter(deleted_at__isnull=True)
    values = apps.get_model("db", "LookupValue")._base_manager.using(alias)
    for code, (before, after) in RENAMES.items():
        states.filter(semantic_code=code, name=before).update(name=after)
        values.filter(category__code="task-status", code=code, deleted_at__isnull=True).update(title=after)

    projects = apps.get_model("db", "Project").objects.using(alias).filter(deleted_at__isnull=True)
    for project in projects.iterator():
        existing = states.filter(project=project)
        if existing.filter(semantic_code="initial_review").exists():
            continue
        matching = existing.filter(name=TITLE).first()
        if matching:
            if matching.semantic_code is None and matching.group == "started":
                existing.filter(pk=matching.pk).update(semantic_code="initial_review")
                continue
            raise ValueError(f"Conflicting initial review state in project {project.pk}")
        sequence = existing.aggregate(last=models.Max("sequence"))["last"] or 0
        analysis = existing.filter(semantic_code="analysis").first()
        if analysis:
            following = existing.filter(sequence__gt=analysis.sequence).order_by("sequence").first()
            sequence = (analysis.sequence + following.sequence) / 2 if following else analysis.sequence + 10000
        else:
            sequence += 10000
        states.bulk_create([
            State(project=project, workspace_id=project.workspace_id, name=TITLE,
                  semantic_code="initial_review", slug=slugify(TITLE, allow_unicode=True),
                  color=COLOR, group="started", sequence=sequence)
        ])
    categories = apps.get_model("db", "LookupCategory").objects.using(alias).filter(
        code="task-status", deleted_at__isnull=True
    )
    for category in categories.iterator():
        position = values.filter(category=category).exclude(code="initial_review").aggregate(last=models.Max("position"))["last"] or 0
        values.update_or_create(category=category, code="initial_review",
                             defaults={"title": TITLE, "position": position + 1, "color": COLOR, "is_active": True, "deleted_at": None})
    fields = apps.get_model("db", "FieldDefinition").objects.using(alias)
    for workspace in apps.get_model("db", "Workspace").objects.using(alias).iterator():
        fields.get_or_create(workspace=workspace, code="ticket_call_date", defaults={
            "title": "تاریخ تیکت", "kind": "date", "config": {"default_dynamic": "today"},
        })


class Migration(migrations.Migration):
    dependencies = [("db", "0203_merged_status_and_empty_reports")]
    operations = [
        migrations.AlterField(
            model_name="state",
            name="semantic_code",
            field=models.CharField(
                blank=True, max_length=50, null=True,
                choices=[
                    ("todo", "باز"), ("queued", "در صف انجام"), ("review", "در دست بررسی"),
                    ("analysis", "در انتظار تحلیل"), ("in_progress", "در حال انجام"),
                    ("done", "انجام شده"), ("merged", "مرج شده"), ("testing", "درخواست تست"),
                    ("test_failed", "تست شده با خطا"), ("test_passed", "تایید تست"),
                    ("initial_review", "بررسی اولیه"), ("not_bug", "عدم اشکال نرم افزار"), ("blocked", "منتظر جواب"), ("duplicate", "تکراری"),
                    ("impossible", "غیرقابل انجام"), ("closed", "بسته"), ("awaiting_customer", "منتظر مشتری"),
                ],
            ),
        ),
        migrations.RunPython(update_catalog, migrations.RunPython.noop),
    ]
