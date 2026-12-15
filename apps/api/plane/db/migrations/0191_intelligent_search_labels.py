"""Rename shipped labels while preserving customized widgets and access grants."""
from django.db import migrations
from django.db.models import F


def rename_labels(apps, schema_editor):
    alias = schema_editor.connection.alias
    permission = apps.get_model("db", "OrganizationPermission")
    for code, old, new in (
        ("Assistant.View", "مشاهدهٔ سرچ هوشمند", "مشاهدهٔ جست و جوی هوشمند"),
        ("Assistant.Insight.View", "مشاهدهٔ پیشنهادهای سرچ هوشمند", "مشاهدهٔ پیشنهادهای جست و جوی هوشمند"),
    ):
        for field in ("name", "description"):
            permission.objects.using(alias).filter(code=code, **{field: old}).update(**{field: new})
    layout = apps.get_model("db", "DashboardConfiguration")
    for row in layout.objects.using(alias).filter(deleted_at__isnull=True).iterator():
        changed = False
        for tab in row.tabs:
            for widget in tab.get("widgets", []):
                if widget.get("type") == "assistant" and widget.get("title") == "سرچ هوشمند":
                    widget["title"] = "جست و جوی هوشمند"
                    changed = True
        if changed:
            layout.objects.using(alias).filter(pk=row.pk).update(tabs=row.tabs, revision=F("revision") + 1)


class Migration(migrations.Migration):
    dependencies = [("db", "0190_smart_search_labels")]
    operations = [migrations.RunPython(rename_labels, migrations.RunPython.noop)]
