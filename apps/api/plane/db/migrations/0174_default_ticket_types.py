"""Add the requested ticket types to existing workspaces without replacing custom types."""

from django.db import migrations


DEFAULT_TICKET_TYPES = (
    ("phone", "تماس تلفنی"),
    ("feature", "قابلیت جدید"),
    ("update", "به‌روزرسانی"),
    ("bug", "خطا"),
)


def seed_ticket_types(apps, schema_editor):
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
        for position, (code, name) in enumerate(DEFAULT_TICKET_TYPES, 1):
            native = IssueType.objects.using(alias).filter(
                workspace=workspace, name=name, deleted_at__isnull=True
            ).first()
            if native is None:
                native = IssueType.objects.using(alias).create(
                    workspace=workspace,
                    name=name,
                    level=position,
                    external_source="crm-entity-engine",
                    external_id=f"ticket-{code}",
                )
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
                version = FormVersion.objects.using(alias).create(
                    layout=form, number=1, schema=layout, change_note="اتصال نوع تیکت موجود"
                )
                form.published = version
                form.save(using=alias, update_fields=["published", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("db", "0173_project_workflow_definitions")]
    operations = [migrations.RunPython(seed_ticket_types, migrations.RunPython.noop)]
