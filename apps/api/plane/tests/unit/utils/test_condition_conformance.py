"""The browser and API must decide the same rule from the same stored JSON values."""

import json
from datetime import datetime
from pathlib import Path

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from plane.app.services.entity_rules import condition, validate_condition

CONTRACT = json.loads((Path(__file__).parents[2] / "fixtures/entity_condition_cases.json").read_text(encoding="utf-8"))
pytestmark = pytest.mark.unit


@pytest.mark.parametrize("zone", CONTRACT["zones"])
@pytest.mark.parametrize("case", CONTRACT["cases"], ids=lambda case: case["id"])
def test_condition_contract_in_each_user_timezone(case, zone, monkeypatch):
    now = datetime.fromisoformat(CONTRACT["clock"].replace("Z", "+00:00"))
    monkeypatch.setattr(timezone, "now", lambda: now)
    with timezone.override(zone):
        validate_condition(case["rule"], case["fields"])
        expected = case["expected"]
        if isinstance(expected, dict):
            expected = expected[zone]
        assert condition(case["rule"], case["values"], case["fields"]) is expected


@pytest.mark.parametrize(
    "rule",
    [
        "not-an-object",
        [],
        {},
        {"op": "and", "rules": []},
        {"op": "or", "rules": [{"field": "value", "op": "empty"}] * 31},
        {"op": "and"},
        {"field": "unknown", "op": "empty"},
        {"field": "value", "op": "unsupported"},
    ],
)
def test_invalid_condition_structure_is_rejected(rule):
    with pytest.raises(ValidationError):
        validate_condition(rule, {"value": {"kind": "short_text"}})


@pytest.mark.parametrize("depth, valid", [(8, True), (9, False)])
def test_nested_condition_limit_is_enforced(depth, valid):
    rule = {"field": "value", "op": "not_empty"}
    for _ in range(depth):
        rule = {"op": "and", "rules": [rule]}
    fields = {"value": {"kind": "short_text"}}
    if valid:
        validate_condition(rule, fields)
        assert condition(rule, {"value": "present"}, fields)
    else:
        with pytest.raises(ValidationError):
            validate_condition(rule, fields)
