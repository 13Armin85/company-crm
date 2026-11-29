from types import SimpleNamespace
from unittest.mock import patch
from datetime import datetime, timezone
from copy import deepcopy

from django.test import SimpleTestCase

from plane.app.services.surface_config import include_form_hidden_table_columns, surface_schema
from plane.app.services.entity_records import record_payload


class FormHiddenSurfaceTests(SimpleTestCase):
    def test_ticket_number_value_is_readable_only_for_table_payload(self):
        workspace = SimpleNamespace(id="workspace")
        entity = SimpleNamespace(
            code="ticket", workspace=workspace, title_field="title", adapter="ticket", view_settings={}
        )
        now = datetime.now(timezone.utc)
        native = SimpleNamespace(id="native", sequence_id=1, created_at=now, updated_at=now)
        field = {
            "code": "ticketid",
            "title": "شماره تیکت",
            "kind": "short_text",
            "config": {"hidden": True},
            "binding": {},
        }
        with (
            patch("plane.app.services.entity_records.all_values", return_value={"ticketid": "T-1"}),
            patch("plane.app.services.entity_records.schema_fields", return_value=({}, {"ticketid": field})),
            patch("plane.app.services.entity_records.compute", side_effect=lambda _fields, values, **_kw: values),
            patch("plane.app.services.entity_records.role_ids", return_value=set()),
            patch("plane.app.services.entity_records.record_edit_actions", return_value={"edit": False}),
            patch("plane.app.services.entity_records.permission", return_value=False),
            patch("plane.app.services.entity_records.relation_link_data", return_value={}),
            patch("plane.app.services.entity_lookups.lookup_allowed", return_value=True),
        ):
            ordinary = record_payload(entity, SimpleNamespace(), native=native)
            table = record_payload(entity, SimpleNamespace(), native=native, include_form_hidden=True)
        self.assertNotIn("ticketid", ordinary["values"])
        self.assertEqual(table["values"]["ticketid"], "T-1")

    def test_hidden_ticket_number_remains_a_table_field(self):
        workspace = SimpleNamespace(id="workspace")
        user = SimpleNamespace(id="user")
        entity = SimpleNamespace(code="ticket", workspace=workspace)
        field = {
            "code": "ticket_number",
            "title": "شماره تیکت",
            "kind": "short_text",
            "is_active": True,
            "hidden_from_form": False,
            "config": {"hidden": True},
            "binding": {},
        }
        definition = {"native": {}, "fields": [], "columns": ["native:عنوان"], "table_tabs": []}
        with (
            patch("plane.app.services.surface_config.configuration", side_effect=lambda *_args: (None, deepcopy(definition))),
            patch("plane.app.services.surface_config.extra_fields", return_value={}),
            patch("plane.app.services.surface_config.EntityType.objects.filter") as entity_query,
            patch("plane.app.services.surface_config.has_permission", return_value=False),
            patch("plane.app.services.surface_config.present_schema", return_value={"fields": []}),
            patch("plane.app.services.surface_config.schema_fields", return_value=({}, {"ticket_number": field})),
            patch("plane.app.services.surface_config.role_ids", return_value=set()),
            patch("plane.app.services.surface_config.designer_schema", return_value={}),
            patch("plane.app.services.entity_lookups.lookup_allowed", return_value=True),
        ):
            entity_query.return_value.first.return_value = entity
            surface = surface_schema(workspace, "ticket", user)
        self.assertEqual(surface["engine_fields"], [])
        self.assertEqual([item["title"] for item in surface["table_fields"]], ["شماره تیکت"])
        self.assertEqual(surface["definition"]["columns"], ["engine:ticket_number", "native:عنوان"])
        self.assertEqual(definition["columns"], ["native:عنوان"])

    def test_form_hidden_columns_remain_in_every_table_tab(self):
        definition = {"columns": ["native:عنوان"], "table_tabs": [{"columns": ["native:عنوان"]}]}
        fields = [
            {"code": "ticketid", "options_surface": "ticket", "hidden_from_form": True, "table_visible": True},
            {"code": "private", "options_surface": "ticket", "hidden_from_form": True, "table_visible": False},
        ]
        include_form_hidden_table_columns(definition, fields)
        self.assertEqual(definition["columns"], ["engine:ticketid", "native:عنوان"])
        self.assertEqual(definition["table_tabs"][0]["columns"], ["engine:ticketid", "native:عنوان"])
