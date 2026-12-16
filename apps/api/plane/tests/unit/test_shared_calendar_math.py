"""Pure interval and official-date facts, without a database or network request."""

from datetime import datetime, timedelta, timezone

import pytest

from plane.app.services.shared_calendar import official_holidays
from plane.app.services.work_time import seconds_in

pytestmark = pytest.mark.unit


def test_work_seconds_clip_night_leave_holes_and_second_boundaries():
    start = datetime(2026, 12, 16, 7, 30, tzinfo=timezone.utc)
    windows = [
        (start, start + timedelta(hours=2)),
        (start + timedelta(hours=3), start + timedelta(hours=8, minutes=30)),
    ]
    assert seconds_in(windows, start - timedelta(hours=4), start + timedelta(hours=12)) == 7.5 * 3600
    assert seconds_in(windows, start + timedelta(hours=2), start + timedelta(hours=3)) == 0
    assert seconds_in(windows, start + timedelta(seconds=17), start + timedelta(seconds=38)) == 21
    assert seconds_in(windows, start + timedelta(hours=9), start + timedelta(hours=20)) == 0
    assert seconds_in([], start, start + timedelta(days=1)) == 0


def test_published_solar_and_lunar_holidays_are_versioned_public_facts():
    data = official_holidays()
    assert data["years"] == [1405, 1406]
    assert len(data["days"]) == 53
    assert "نوروز" in data["days"]["2026-03-21"]
    assert "انقلاب" in data["days"]["2027-02-11"]
    assert "عید فطر" in data["days"]["2027-03-10"]
    assert all(url.startswith("https://calendar.ut.ac.ir/") for url in data["sources"].values())
