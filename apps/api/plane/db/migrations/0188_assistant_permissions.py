from django.db import migrations


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    workspace_model = apps.get_model("db", "Workspace")
    permission_model = apps.get_model("db", "OrganizationPermission")
    for workspace in workspace_model.objects.using(alias).filter(deleted_at__isnull=True).iterator():
        for code, name in (
            ("Assistant.View", "مشاهدهٔ دستیار هوشمند"),
            ("Assistant.Insight.View", "مشاهدهٔ پیشنهادهای دستیار هوشمند"),
        ):
            permission_model.objects.using(alias).get_or_create(
                workspace_id=workspace.id,
                code=code,
                defaults={
                    "name": name,
                    "description": name,
                    "category": "Assistant",
                    "is_active": True,
                    "is_delegatable": False,
                },
            )


class Migration(migrations.Migration):
    dependencies = [("db", "0187_notification_controls_and_audit_indexes")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
