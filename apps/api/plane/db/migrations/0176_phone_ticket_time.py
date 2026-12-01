"""Collect the actual call interval when a phone ticket is created."""

from django.db import migrations


def add_phone_time(apps, schema_editor):
    alias = schema_editor.connection.alias
    EntityType = apps.get_model("db", "EntityType")
    FieldDefinition = apps.get_model("db", "FieldDefinition")
    FormLayout = apps.get_model("db", "FormLayout")
    FormVersion = apps.get_model("db", "FormVersion")

    fields = (
        ("ticket_phone_started_at", "شروع تماس"),
        ("ticket_phone_ended_at", "پایان تماس"),
    )

    def add_bindings(layout):
        layout = dict(layout or {"tabs": [], "sections": []})
        sections = list(layout.get("sections") or [])
        bound = {binding.get("field") for section in sections for binding in section.get("bindings", [])}
        missing = [code for code, _ in fields if code not in bound]
        if not missing:
            return layout, False
        section = next((item for item in sections if item.get("id") == "phone_details"), None)
        if section is None:
            section = {"id": "phone_details", "title": "جزئیات تماس تلفنی", "columns": 1, "bindings": []}
            sections.append(section)
        section["bindings"] = [*section.get("bindings", []), *({"field": code, "required": True} for code in missing)]
        return {**layout, "sections": sections}, True

    for phone in EntityType.objects.using(alias).filter(parent__code="ticket", title="تماس تلفنی").iterator():
        for code, title in fields:
            FieldDefinition.objects.using(alias).get_or_create(
                workspace_id=phone.workspace_id,
                code=code,
                defaults={"title": title, "kind": "datetime", "config": {"required": True}},
            )
        form = FormLayout.objects.using(alias).filter(entity=phone).select_related("published").first()
        if form is None:
            continue
        published_layout, changed = add_bindings(form.published.schema if form.published else None)
        if not changed:
            continue
        form.draft, _ = add_bindings(form.draft)
        last = FormVersion.objects.using(alias).filter(layout=form).order_by("-number").first()
        form.published = FormVersion.objects.using(alias).create(
            layout=form,
            number=(last.number if last else 0) + 1,
            schema=published_layout,
            change_note="افزودن زمان شروع و پایان تماس",
        )
        form.save(using=alias, update_fields=["draft", "published", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("db", "0175_phone_ticket_reason")]
    operations = [migrations.RunPython(add_phone_time, migrations.RunPython.noop)]
