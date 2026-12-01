"""Replace a legacy unbound ticket status input with the native work state."""

from copy import deepcopy

from django.db import migrations


def bind_ticket_status(apps, schema_editor):
    alias = schema_editor.connection.alias
    EntityType = apps.get_model("db", "EntityType")
    FieldDefinition = apps.get_model("db", "FieldDefinition")
    FormLayout = apps.get_model("db", "FormLayout")
    FormVersion = apps.get_model("db", "FormVersion")

    def replace(layout):
        layout = deepcopy(layout or {})
        bindings = [binding for section in layout.get("sections", []) for binding in section.get("bindings", [])]
        if any(binding.get("source") == "work_status" for binding in bindings):
            return layout, False
        old = next(
            (binding for binding in bindings if binding.get("field") == "task_status" and not binding.get("source")),
            None,
        )
        if old is None:
            return layout, False
        old["field"] = "ticket_state"
        old["source"] = "work_status"
        # The old select default is a lookup code, not a project State id.
        old.pop("default", None)
        return layout, True

    for ticket in EntityType.objects.using(alias).filter(code="ticket", parent__isnull=True, adapter="ticket").iterator():
        if not FieldDefinition.objects.using(alias).filter(workspace_id=ticket.workspace_id, code="ticket_state").exists():
            continue
        form = FormLayout.objects.using(alias).filter(entity=ticket).select_related("published").first()
        if form is None or form.published is None:
            continue
        published_layout, changed = replace(form.published.schema)
        if not changed:
            continue
        form.draft, _ = replace(form.draft)
        latest = FormVersion.objects.using(alias).filter(layout=form).order_by("-number").first()
        form.published = FormVersion.objects.using(alias).create(
            layout=form,
            number=(latest.number if latest else 0) + 1,
            schema=published_layout,
            change_note="اتصال وضعیت تیکت به وضعیت واقعی کار",
        )
        form.save(using=alias, update_fields=["draft", "published", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("db", "0176_phone_ticket_time")]
    operations = [migrations.RunPython(bind_ticket_status, migrations.RunPython.noop)]
