from django.db import migrations
from django.utils import timezone


def retire(apps, schema_editor):
    Permission = apps.get_model("db", "OrganizationPermission")
    Permission.objects.using(schema_editor.connection.alias).filter(
        code__in=["WorkEvent.Create", "WorkEvent.Manage"]
    ).update(is_active=False, updated_at=timezone.now())


def restore(apps, schema_editor):
    Permission = apps.get_model("db", "OrganizationPermission")
    Permission.objects.using(schema_editor.connection.alias).filter(
        code__in=["WorkEvent.Create", "WorkEvent.Manage"]
    ).update(is_active=True, updated_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("db", "0198_ticket_extension_review_permission")]
    operations = [migrations.RunPython(retire, restore)]
