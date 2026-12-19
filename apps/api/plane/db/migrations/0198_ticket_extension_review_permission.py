from django.db import migrations


def add_permission(apps, schema_editor):
    Workspace = apps.get_model("db", "Workspace")
    Permission = apps.get_model("db", "OrganizationPermission")
    for workspace_id in Workspace.objects.using(schema_editor.connection.alias).values_list("id", flat=True).iterator():
        Permission.objects.using(schema_editor.connection.alias).update_or_create(
            workspace_id=workspace_id, code="Ticket.Extension.Review",
            defaults={"name": "دریافت، مشاهده و بررسی درخواست‌های افزایش مهلت تیکت", "description": "تعیین گیرندگان و بررسی‌کنندگان درخواست افزایش مهلت تیکت از تنظیمات دسترسی؛ بدون وابستگی به سمت یا واحد سازمانی.", "category": "Ticket", "is_active": True, "is_delegatable": False},
        )


class Migration(migrations.Migration):
    dependencies = [("db", "0197_daily_creation_and_leave_approval_signature")]
    operations = [migrations.RunPython(add_permission, migrations.RunPython.noop)]
