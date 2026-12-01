"""Add an administrator-managed reason choice to phone ticket forms."""

from django.db import migrations


def add_phone_reason(apps, schema_editor):
    alias = schema_editor.connection.alias
    EntityType = apps.get_model("db", "EntityType")
    FieldDefinition = apps.get_model("db", "FieldDefinition")
    FormLayout = apps.get_model("db", "FormLayout")
    FormVersion = apps.get_model("db", "FormVersion")
    LookupCategory = apps.get_model("db", "LookupCategory")
    LookupValue = apps.get_model("db", "LookupValue")
    Workspace = apps.get_model("db", "Workspace")
    field_code = "ticket_phone_reason"

    def add_binding(layout):
        layout = dict(layout or {"tabs": [], "sections": []})
        sections = list(layout.get("sections") or [])
        if any(binding.get("field") == field_code for section in sections for binding in section.get("bindings", [])):
            return layout, False
        sections.append(
            {
                "id": "phone_details",
                "title": "جزئیات تماس تلفنی",
                "columns": 1,
                "bindings": [{"field": field_code, "required": True}],
            }
        )
        return {**layout, "sections": sections}, True

    for workspace in Workspace.objects.using(alias).all().iterator():
        phone = EntityType.objects.using(alias).filter(
            workspace=workspace, parent__code="ticket", title="تماس تلفنی"
        ).first()
        if phone is None:
            continue
        category, _ = LookupCategory.objects.using(alias).get_or_create(
            workspace=workspace,
            code="ticket-phone-reason",
            defaults={"title": "موضوع تماس تلفنی"},
        )
        for position, (code, title) in enumerate(
            (("guidance", "راهنمایی"), ("follow_up", "پیگیری"), ("support", "رفع مشکل"))
        ):
            LookupValue.objects.using(alias).get_or_create(
                category=category,
                code=code,
                defaults={"title": title, "position": position},
            )
        FieldDefinition.objects.using(alias).get_or_create(
            workspace=workspace,
            code=field_code,
            defaults={
                "title": "موضوع تماس تلفنی",
                "kind": "select",
                "config": {"required": True, "lookup_codes": True},
                "lookup": category,
            },
        )
        form = FormLayout.objects.using(alias).filter(entity=phone).select_related("published").first()
        if form is None:
            continue
        published_layout, changed = add_binding(form.published.schema if form.published else None)
        if not changed:
            continue
        form.draft, _ = add_binding(form.draft)
        last = FormVersion.objects.using(alias).filter(layout=form).order_by("-number").first()
        form.published = FormVersion.objects.using(alias).create(
            layout=form,
            number=(last.number if last else 0) + 1,
            schema=published_layout,
            change_note="افزودن موضوع تماس تلفنی",
        )
        form.save(using=alias, update_fields=["draft", "published", "updated_at"])


class Migration(migrations.Migration):
    dependencies = [("db", "0174_default_ticket_types")]
    operations = [migrations.RunPython(add_phone_reason, migrations.RunPython.noop)]
