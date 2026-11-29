"""Dashboard summaries must expose readable text, even for stored rich text."""

from plane.app.services.dashboard_widgets import _activity_value, _display_text
from plane.app.services.dashboard_widgets import _table_display_values
from django.test import SimpleTestCase
from types import SimpleNamespace
from unittest.mock import patch


def test_rich_text_is_stripped_before_activity_truncation():
    value = '<p class="editor-paragraph-block" data-id="123">شرح تازه &amp; دقیق</p>'
    assert _activity_value(value, {}) == "شرح تازه & دقیق"
    assert _activity_value("<p>" + "الف" * 90 + "</p>", {}) == ("الف" * 90)[:80]


def test_dashboard_text_preserves_word_boundaries():
    assert _display_text("<p>خط اول</p><p>خط دوم</p>") == "خط اول خط دوم"


class LatestWorkTableTests(SimpleTestCase):
    def test_user_relation_and_choice_columns_receive_display_titles(self):
        kinds = {"recipient": "user", "municipality": "relation", "priority": "select", "ticketid": "short_text"}
        query = SimpleNamespace(
            entity=SimpleNamespace(code="sample"),
            spec={"columns": [{"field": path} for path in kinds]},
            describe=lambda path: {"kind": kinds[path], "title": path},
        )
        payload = {"results": [{"values": {
            "recipient": "user-id", "municipality": "city-id", "priority": "high", "ticketid": "TK-2048"
        }}]}
        labels = {
            "recipient": {"user-id": {"title": "گیرنده نمونه"}},
            "municipality": {"city-id": {"title": "شهرداری نمونه"}},
            "priority": {"high": {"title": "زیاد"}},
        }
        with patch("plane.app.services.entity_view_export.value_labels", side_effect=lambda _query, rows: {
            path: labels.get(path, {}) for path in rows[0]["values"]
        }):
            result = _table_display_values(payload, query, SimpleNamespace(), SimpleNamespace())
        row = result["results"][0]
        self.assertEqual(row["display_values"], {
            "recipient": "گیرنده نمونه", "municipality": "شهرداری نمونه", "priority": "زیاد"
        })
        self.assertEqual(row["values"]["ticketid"], "TK-2048")
