"""Complete the requested support ticket choices and their initial order."""

from django.db import migrations


STANDARD = (
    ("support-solved", "با پشتیبانی حل شد"),
    ("bug", "خطا"),
    ("feature", "قابلیت جدید"),
    ("update", "به‌روزرسانی"),
    ("it-service", "خدمات IT"),
    ("other", "سایر مشکلات"),
    # The existing telephone type remains available for the telephone support flow.
    ("phone", "تماس تلفنی"),
)


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    Workspace = apps.get_model("db", "Workspace")
    IssueType = apps.get_model("db", "IssueType")
    EntityType = apps.get_model("db", "EntityType")
    FormLayout = apps.get_model("db", "FormLayout")
    FormVersion = apps.get_model("db", "FormVersion")

    for workspace in Workspace.objects.using(alias).all().iterator():
        root = EntityType.objects.using(alias).filter(
            workspace=workspace, code="ticket", parent__isnull=True
        ).first()
        if root is None:
            continue
        standard_rows = []
        for code, name in STANDARD:
            native = IssueType.objects.using(alias).filter(
                workspace=workspace, name=name, deleted_at__isnull=True
            ).first()
            if native is None:
                native = IssueType.objects.using(alias).create(
                    workspace=workspace,
                    name=name,
                    external_source="crm-entity-engine",
                    external_id=f"ticket-{code}",
                )
            standard_rows.append(native)
            subtype_code = (
                native.external_id
                if native.external_source == "crm-entity-engine"
                else f"issue-type-{native.id}"
            )
            subtype, _ = EntityType.objects.using(alias).get_or_create(
                workspace=workspace,
                code=subtype_code,
                defaults={
                    "parent": root,
                    "title": native.name,
                    "description": native.description,
                    "is_active": native.is_active,
                    "title_field": root.title_field,
                    "record_permissions": root.record_permissions,
                },
            )
            layout = {"tabs": [], "sections": []}
            form, created = FormLayout.objects.using(alias).get_or_create(
                entity=subtype, defaults={"draft": layout}
            )
            if created:
                form.published = FormVersion.objects.using(alias).create(
                    layout=form, number=1, schema=layout,
                    change_note="اتصال نوع تیکت موجود",
                )
                form.save(using=alias, update_fields=["published", "updated_at"])
        standard_ids = {row.id for row in standard_rows}
        custom_rows = list(IssueType.objects.using(alias).filter(
            workspace=workspace, is_active=True, deleted_at__isnull=True, is_epic=False
        ).exclude(id__in=standard_ids).order_by("level", "name", "id"))
        for position, row in enumerate([*standard_rows, *custom_rows], 1):
            IssueType.objects.using(alias).filter(id=row.id).update(level=position)


class Migration(migrations.Migration):
    dependencies = [("db", "0179_daily_report_item_interval")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
