"""Rename standard ticket types in place, retaining IDs, forms and workflows."""
from django.db import migrations
from django.db.models import Q

TITLES = (
    ("support-solved", ("حل پشتیبانی", "با پشتیبانی حل شد", "پشتیبانی"), "پشتیبانی نرم افزار"),
    ("bug", ("خطا",), "خطای نرم افزار"),
    ("feature", ("قابلیت", "قابلیت جدید"), "قابلیت نرم افزار"),
    ("update", ("به‌روزرسانی", "به روزرسانی", "به روز رسانی", "بروزرسانی"), "به روز رسانی نرم افزار"),
)


def rename(apps, schema_editor):
    Type = apps.get_model("db", "IssueType")
    Entity = apps.get_model("db", "EntityType")
    alias = schema_editor.connection.alias
    for code, old, title in TITLES:
        rows = Type.objects.using(alias).filter(deleted_at__isnull=True).filter(
            Q(external_source="crm-entity-engine", external_id=f"ticket-{code}") | Q(name__in=old)
        )
        ids = list(rows.values_list("id", flat=True))
        rows.update(name=title)
        Entity.objects.using(alias).filter(parent__adapter="ticket", deleted_at__isnull=True).filter(
            Q(code=f"ticket-{code}") | Q(code__in=[f"issue-type-{identifier}" for identifier in ids]) | Q(title__in=old)
        ).update(title=title)


def restore(apps, schema_editor):
    Type = apps.get_model("db", "IssueType")
    Entity = apps.get_model("db", "EntityType")
    alias = schema_editor.connection.alias
    for code, old, title in TITLES:
        rows = Type.objects.using(alias).filter(deleted_at__isnull=True, name=title)
        ids = list(rows.values_list("id", flat=True))
        rows.update(name=old[0])
        Entity.objects.using(alias).filter(parent__adapter="ticket", deleted_at__isnull=True, title=title).filter(
            Q(code=f"ticket-{code}") | Q(code__in=[f"issue-type-{identifier}" for identifier in ids])
        ).update(title=old[0])


class Migration(migrations.Migration):
    dependencies = [("db", "0199_retire_event_permission_overrides")]
    operations = [migrations.RunPython(rename, restore)]
