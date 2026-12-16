"""Persist the rollout date so historical calendars retain their original precedence."""

from zoneinfo import ZoneInfo
from django.db import migrations
from django.utils import timezone


def activate(apps, schema_editor):
    Workspace = apps.get_model("db", "Workspace")
    Configuration = apps.get_model("db", "SurfaceConfiguration")
    today = timezone.now().astimezone(ZoneInfo("Asia/Tehran")).date().isoformat()
    for workspace in Workspace.objects.filter(deleted_at__isnull=True).iterator():
        row, created = Configuration.objects.get_or_create(
            workspace=workspace, code="work-calendar", defaults={"definition": {"shared_from": today}}
        )
        if not created and not row.definition.get("shared_from"):
            row.definition = {**row.definition, "shared_from": today}
            row.save(update_fields=["definition"])


class Migration(migrations.Migration):
    dependencies = [("db", "0192_shared_calendar_work_sessions")]
    operations = [migrations.RunPython(activate, migrations.RunPython.noop)]
