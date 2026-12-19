"""The additive calendar field must also accept inserts from the previous release."""

import importlib

import pytest
from django.db import connection, models
from plane.db.models import WorkEvent

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.contract]


def test_previous_event_insert_still_works_after_the_visibility_migration():
    assert "test" in connection.settings_dict["NAME"].lower()
    migration = importlib.import_module("plane.db.migrations.0195_work_event_company_visibility")
    field = migration.Migration.operations[0].field.clone()
    assert field.db_default == WorkEvent._meta.get_field("visibility").db_default == "personal"

    class LegacyCalendarEvent(models.Model):
        class Meta:
            app_label = "db"
            managed = False
            db_table = "crm_calendar_visibility_rollback_probe"

    with connection.schema_editor() as editor:
        editor.create_model(LegacyCalendarEvent)
    try:
        with connection.cursor() as cursor:
            cursor.execute("INSERT INTO crm_calendar_visibility_rollback_probe DEFAULT VALUES")
        field.contribute_to_class(LegacyCalendarEvent, "visibility")
        with connection.schema_editor() as editor:
            editor.add_field(LegacyCalendarEvent, field)
        with connection.cursor() as cursor:
            # The old application does not know this column exists.
            cursor.execute("INSERT INTO crm_calendar_visibility_rollback_probe DEFAULT VALUES")
            cursor.execute("SELECT visibility FROM crm_calendar_visibility_rollback_probe")
            assert cursor.fetchall() == [("personal",), ("personal",)]
    finally:
        with connection.schema_editor() as editor:
            editor.delete_model(LegacyCalendarEvent)
