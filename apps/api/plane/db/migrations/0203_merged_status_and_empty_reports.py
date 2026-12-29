"""Add the merged step to existing projects and reopen empty daily reports."""

from django.db import migrations, models
from django.db.models import Exists, F, OuterRef
from django.utils.text import slugify


TITLE = "مرج شده"
COLOR = "#14b8a6"


def status_insertion_index(codes):
    if "testing" in codes and ("done" not in codes or codes.index("done") < codes.index("testing")):
        return codes.index("testing")
    return codes.index("done") + 1 if "done" in codes else len(codes)


def project_status_code(state):
    if state.semantic_code:
        return state.semantic_code
    name = " ".join(state.name.replace("\u200c", " ").casefold().split())
    return {
        "مرج شده": "merged",
        "merged": "merged",
        "انجام شده": "done",
        "done": "done",
        "درخواست تست": "testing",
        "در حال تست": "testing",
        "testing": "testing",
    }.get(name)


def add_merged_status(apps, schema_editor):
    alias = schema_editor.connection.alias
    State = apps.get_model("db", "State")
    state_rows = State._base_manager.using(alias)
    projects = apps.get_model("db", "Project").objects.using(alias).filter(deleted_at__isnull=True)
    for project in projects.only("id", "workspace_id").iterator():
        states = list(state_rows.filter(project=project, deleted_at__isnull=True).order_by("sequence", "id"))
        merged = next((state for state in states if project_status_code(state) == "merged"), None)
        candidates = [state for state in states if state != merged and state.group != "triage"]
        index = status_insertion_index([project_status_code(state) for state in candidates])
        before = candidates[index - 1].sequence if index else None
        after = candidates[index].sequence if index < len(candidates) else None
        if before is not None and after is not None:
            sequence = before + (after - before) / 2
            if not before < sequence < after:
                for position, state in enumerate(candidates, 1):
                    state.sequence = position * 10000
                state_rows.bulk_update(candidates, ["sequence"])
                sequence = index * 10000 + 5000
        elif before is not None:
            sequence = before + 10000
        else:
            sequence = after - 10000 if after is not None else 10000
        if merged:
            state_rows.filter(pk=merged.pk).update(semantic_code="merged", group="completed", sequence=sequence)
        else:
            # State.save normally pushes new rows to the end of the project.
            state_rows.bulk_create([
                State(
                    project_id=project.pk, workspace_id=project.workspace_id, name=TITLE, color=COLOR,
                    semantic_code="merged", slug=slugify(TITLE, allow_unicode=True), group="completed", sequence=sequence,
                )
            ])

    values = apps.get_model("db", "LookupValue")._base_manager.using(alias)
    categories = apps.get_model("db", "LookupCategory").objects.using(alias).filter(
        code="task-status", deleted_at__isnull=True
    )
    for category in categories.iterator():
        choices = list(values.filter(category=category, deleted_at__isnull=True).exclude(code="merged").order_by("position", "id"))
        index = status_insertion_index([choice.code for choice in choices])
        merged, _ = values.update_or_create(
            category=category,
            code="merged",
            defaults={"title": TITLE, "is_active": True, "deleted_at": None, "color": COLOR},
        )
        choices.insert(index, merged)
        for position, choice in enumerate(choices):
            choice.position = position
        values.bulk_update(choices, ["position"])


def reopen_empty_reports(apps, schema_editor):
    alias = schema_editor.connection.alias
    reports = apps.get_model("db", "DailyReport").objects.using(alias)
    items = apps.get_model("db", "DailyReportItem").objects.using(alias)
    reports.filter(status="submitted", deleted_at__isnull=True).filter(
        ~Exists(items.filter(report_id=OuterRef("pk"), deleted_at__isnull=True))
    ).update(status="draft", submitted_at=None, first_submitted_at=None, is_late=False, revision=F("revision") + 1)


class Migration(migrations.Migration):
    dependencies = [("db", "0202_ticket_revision_and_state_semantics")]

    operations = [
        migrations.AlterField(
            model_name="state",
            name="semantic_code",
            field=models.CharField(
                blank=True, max_length=50, null=True,
                choices=[
                    ("todo", "باز"), ("queued", "در صف انجام"), ("review", "در دست بررسی"),
                    ("analysis", "در انتظار تحلیل"), ("in_progress", "در حال انجام"),
                    ("done", "انجام شده"), ("merged", TITLE), ("testing", "در حال تست"),
                    ("test_failed", "تست شده با خطا"), ("test_passed", "تست شده نهایی"),
                    ("not_bug", "عدم اشکال برنامه"), ("blocked", "منتظر جواب"), ("duplicate", "تکراری"),
                    ("impossible", "غیر قابل انجام"), ("closed", "بسته"), ("awaiting_customer", "منتظر مشتری"),
                ],
            ),
        ),
        migrations.RunPython(add_merged_status, migrations.RunPython.noop),
        migrations.RunPython(reopen_empty_reports, migrations.RunPython.noop),
    ]
