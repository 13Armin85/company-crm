"""Register an independent read permission without changing any role assignments."""

from django.db import migrations


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    Workspace = apps.get_model("db", "Workspace")
    Permission = apps.get_model("db", "OrganizationPermission")
    for workspace in Workspace.objects.using(alias).filter(deleted_at__isnull=True):
        Permission.objects.using(alias).get_or_create(
            workspace_id=workspace.id,
            code="Issue.ViewUnprojected",
            defaults={
                "name": "کارها: مشاهدهٔ تیکت‌های بدون پروژه",
                "description": "مشاهدهٔ تیکت‌های بدون پروژهٔ همهٔ کاربران؛ این مجوز دسترسی به پروژه‌ها یا ویرایش تیکت را اضافه نمی‌کند.",
                "category": "Issue",
                "is_active": True,
                "is_delegatable": False,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("db", "0182_standard_work_statuses")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
