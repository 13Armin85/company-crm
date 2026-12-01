from copy import deepcopy

import pytest

from plane.app.services.dashboard_layout import WIDGETS, make_widget, starter_widgets, validate_tabs

pytestmark = pytest.mark.unit


def test_referrals_are_available_in_gallery_but_not_automatically_added():
    assert WIDGETS["referred-by-me"] == "ارجاع شده توسط من"
    assert all(widget["type"] != "referred-by-me" for widget in starter_widgets())


def test_referred_widget_can_be_added_and_moved_in_the_saved_layout():
    widget = make_widget("referred-by-me", [])
    widget.update(x=3, y=4, w=6)
    original = [{"id": "personal", "title": "شخصی", "widgets": [widget]}]
    saved = validate_tabs(original)
    assert saved == original
    assert saved is not original
    moved = deepcopy(saved)
    moved[0]["widgets"][0].update(x=0, y=7)
    assert validate_tabs(moved)[0]["widgets"][0]["y"] == 7
    assert saved[0]["widgets"][0]["y"] == 4


def test_referred_widget_can_be_removed_without_changing_other_widgets():
    ordinary = make_widget("my-work", [])
    referred = make_widget("referred-by-me", [ordinary])
    tabs = [{"id": "personal", "title": "شخصی", "widgets": [ordinary, referred]}]
    saved = validate_tabs(tabs)
    saved[0]["widgets"] = [widget for widget in saved[0]["widgets"] if widget["id"] != referred["id"]]
    assert validate_tabs(saved)[0]["widgets"] == [ordinary]
