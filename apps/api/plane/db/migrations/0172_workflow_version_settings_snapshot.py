from django.db import migrations, models


def snapshot_existing_versions(apps, schema_editor):
    WorkflowVersion = apps.get_model("db", "WorkflowVersion")
    alias = schema_editor.connection.alias
    for version in WorkflowVersion.objects.using(alias).select_related("definition").iterator():
        version.settings_snapshot = version.definition.settings
        version.save(update_fields=["settings_snapshot"])


class Migration(migrations.Migration):
    dependencies = [("db", "0171_correspondence_notification_preferences")]
    operations = [
        migrations.AddField(
            model_name="workflowversion",
            name="settings_snapshot",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.RunPython(snapshot_existing_versions, migrations.RunPython.noop),
    ]
