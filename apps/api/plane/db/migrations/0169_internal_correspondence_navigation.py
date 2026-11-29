"""Expose the internal correspondence section in existing workspace menus."""

from django.db import migrations


ITEMS = [
    {"code": "correspondence-mine", "path": "/correspondence", "label": "درخواست‌های من", "icon": "FileText", "end": True},
    {"code": "correspondence-new", "path": "/correspondence/new", "label": "ایجاد درخواست", "icon": "Plus", "end": True},
    {"code": "correspondence-drafts", "path": "/correspondence/drafts", "label": "پیش‌نویس‌ها", "icon": "FileText", "end": True},
    {"code": "correspondence-action", "path": "/correspondence/action", "label": "موارد نیازمند اقدام", "icon": "Inbox", "end": True},
    {"code": "correspondence-history", "path": "/correspondence/history", "label": "تاریخچه", "icon": "History", "end": True},
]
LEAVE_ITEM = {"code": "leave-requests", "path": "/leave-requests", "label": "درخواست مرخصی", "icon": "CalendarOff", "end": False}


def add_section(apps, schema_editor):
    SurfaceConfiguration = apps.get_model("db", "SurfaceConfiguration")
    for document in SurfaceConfiguration.objects.using(schema_editor.connection.alias).filter(code="crm-navigation"):
        definition = document.definition if isinstance(document.definition, dict) else {}
        categories = definition.get("categories") if isinstance(definition.get("categories"), list) else []
        if any(isinstance(item, dict) and item.get("id") == "correspondence" for item in categories):
            continue
        home = next((item for item in categories if isinstance(item, dict) and item.get("id") == "home"), None)
        leave = LEAVE_ITEM
        if home is not None:
            original = home.get("items") if isinstance(home.get("items"), list) else []
            leave = next((item for item in original if isinstance(item, dict) and item.get("code") == "leave-requests"), LEAVE_ITEM)
            home["items"] = [item for item in original if not isinstance(item, dict) or item.get("code") != "leave-requests"]
        section = {
            "id": "correspondence",
            "label": "مکاتبات داخلی",
            "title": "مکاتبات داخلی",
            "icon": "FileText",
            "items": [*ITEMS, leave],
        }
        position = categories.index(home) + 1 if home is not None else 0
        categories.insert(position, section)
        definition["categories"] = categories
        document.definition = definition
        document.save(update_fields=["definition"])


class Migration(migrations.Migration):
    dependencies = [("db", "0168_crm_notification_preferences")]
    operations = [migrations.RunPython(add_section, migrations.RunPython.noop)]
