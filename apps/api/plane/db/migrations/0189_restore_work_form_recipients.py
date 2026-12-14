"""Restore the requested recipient input once; later designer removals stay removed."""

from copy import deepcopy

from django.db import migrations


def recipient_layout(layout, inherited=False):
    result = deepcopy(layout or {})
    sections = result.setdefault("sections", [])
    if inherited:
        for section in sections:
            section["bindings"] = [binding for binding in section.get("bindings", [])
                                   if binding.get("source") != "assignee_ids"
                                   and binding.get("field") not in {"assignee", "ticket_assignees"}]
        return result
    existing = [
        binding for section in sections for binding in section.get("bindings", [])
        if binding.get("source") == "assignee_ids"
        or binding.get("field") in {"assignee", "ticket_assignees"}
    ]
    if existing:
        for binding in existing:
            binding.update(hidden=False, readonly=False, visible_if=None)
    else:
        binding = {"field": "ticket_assignees", "source": "assignee_ids", "required": False}
        if sections:
            section = next((row for row in sections if any(
                entry.get("source") == "name" or entry.get("field") == "title"
                for entry in row.get("bindings", [])
            )), sections[0])
            position = next((index + 1 for index, row in enumerate(section.get("bindings", []))
                             if row.get("source") == "name" or row.get("field") == "title"), 0)
            section.setdefault("bindings", []).insert(position, binding)
        else:
            sections.append({"id": "recipient", "columns": result.get("columns", 2), "bindings": [binding]})
    return result


def restore_recipients(apps, schema_editor):
    alias = schema_editor.connection.alias
    EntityType = apps.get_model("db", "EntityType")
    FieldDefinition = apps.get_model("db", "FieldDefinition")
    FormLayout = apps.get_model("db", "FormLayout")
    FormVersion = apps.get_model("db", "FormVersion")
    for root in EntityType.objects.using(alias).filter(adapter="ticket", parent__isnull=True, deleted_at__isnull=True):
        FieldDefinition.objects.using(alias).get_or_create(
            workspace_id=root.workspace_id, code="ticket_assignees",
            defaults={"title": "گیرنده", "kind": "user", "config": {"multiple": True, "depends_on": "project"}},
        )
        for field in FieldDefinition.objects.using(alias).filter(
            workspace_id=root.workspace_id, code__in=["ticket_assignees", "assignee"], kind="user",
        ):
            field.is_active, field.hidden_from_form = True, False
            field.config = {**field.config, "hidden": False, "readonly": False}
            field.save(using=alias, update_fields=["config", "is_active", "hidden_from_form"])
        forms = list(FormLayout.objects.using(alias).filter(entity=root).select_related("published"))
        forms += list(FormLayout.objects.using(alias).filter(entity__parent=root).select_related("published"))
        for form in forms:
            if not form.published_id:
                continue
            # Inherited forms receive the restored recipient from the root form.
            published = recipient_layout(form.published.schema, form.entity_id != root.id and not form.published.schema.get("independent"))
            draft = recipient_layout(form.draft, form.entity_id != root.id and not form.draft.get("independent"))
            if published == form.published.schema and draft == form.draft:
                continue
            if published != form.published.schema:
                latest = FormVersion.objects.using(alias).filter(layout=form).order_by("-number").first()
                form.published = FormVersion.objects.using(alias).create(
                    layout=form, number=latest.number + 1, schema=published,
                    change_note="بازگرداندن ورودی قابل تنظیم گیرنده به فرم کار",
                )
            form.draft = draft
            form.revision += 1
            form.save(using=alias, update_fields=["draft", "published", "revision", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("db", "0188_assistant_permissions")]
    operations = [migrations.RunPython(restore_recipients, migrations.RunPython.noop)]
