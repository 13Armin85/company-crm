# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

import csv
from io import StringIO

import pytest

from plane.utils.porters.formatters import CSVFormatter


def _read_rows(content):
    return list(csv.reader(StringIO(content.removeprefix("\ufeff"))))


@pytest.mark.unit
class TestPorterCSVFormatterSanitization:
    """CSV exports must not emit formula-triggering values, including in header rows."""

    def test_data_values_are_sanitized(self):
        content = CSVFormatter().encode([{"name": "=1+2"}])
        rows = _read_rows(content)
        assert rows[1][0] == "'=1+2"

    def test_prettified_headers_are_sanitized(self):
        content = CSVFormatter().encode([{"=evil_header": "value"}])
        rows = _read_rows(content)
        assert rows[0][0] == "'=Evil Header"

    def test_raw_headers_are_sanitized(self):
        content = CSVFormatter(prettify_headers=False).encode([{"=evil": "value"}])
        rows = _read_rows(content)
        assert rows[0][0] == "'=evil"

    def test_persian_quotes_multiline_and_bom_roundtrip(self):
        value = 'متن فارسی، "نقل قول"\nخط دوم'
        formatter = CSVFormatter(prettify_headers=False)
        content = formatter.encode([{"title": value, "empty": None}])
        assert content.startswith("\ufeff")
        assert _read_rows(content)[1] == [value, ""]
        assert formatter.decode(content)[0]["title"] == value

    @pytest.mark.parametrize("value", ["  =1+2", "\n@SUM(A1)", "\t+1", "\r-2", "   @test"])
    def test_whitespace_cannot_bypass_formula_protection(self, value):
        from plane.utils.csv_utils import sanitize_csv_value
        from plane.app.services.entity_view_export import safe_text

        assert sanitize_csv_value(value) == "'" + value
        assert safe_text(value) == "'" + value
        assert _read_rows(CSVFormatter().encode([{"name": value}]))[1][0] == "'" + value

    def test_numeric_values_remain_numeric_and_normal_text_is_unchanged(self):
        from plane.utils.csv_utils import sanitize_csv_value

        assert sanitize_csv_value(-12) == -12
        assert sanitize_csv_value("متن فارسی") == "متن فارسی"

    def test_schema_export_keeps_headers_for_empty_results(self):
        from unittest.mock import patch
        from plane.utils.exporters.formatters import CSVFormatter as SchemaCSVFormatter

        formatter = SchemaCSVFormatter()
        with patch.object(formatter, "_get_field_info", return_value=(["title"], {"title": "عنوان"})):
            name, content = formatter.format("empty", [], object)
        assert name == "empty.csv"
        assert content.startswith("\ufeff")
        assert _read_rows(content) == [["عنوان"]]
