"""Correct standard labels without replacing types or changing existing tickets."""

from django.db import migrations
from django.db.models import Q


def rename(apps, schema_editor):
    alias = schema_editor.connection.alias
    IssueType = apps.get_model("db", "IssueType")
    EntityType = apps.get_model("db", "EntityType")
    for code, old, new in (
        ("support-solved", "با پشتیبانی حل شد", "حل پشتیبانی"),
        ("other", "سایر مشکلات", "سایر"),
    ):
        native = IssueType.objects.using(alias).filter(deleted_at__isnull=True).filter(
            Q(external_source="crm-entity-engine", external_id=f"ticket-{code}") | Q(name=old)
        )
        ids = list(native.values_list("id", flat=True))
        native.update(name=new)
        EntityType.objects.using(alias).filter(parent__code="ticket").filter(
            Q(code=f"ticket-{code}") | Q(code__in=[f"issue-type-{identifier}" for identifier in ids]) | Q(title=old)
        ).update(title=new)


class Migration(migrations.Migration):
    dependencies = [("db", "0180_standard_ticket_types")]
    operations = [migrations.RunPython(rename, migrations.RunPython.noop)]
