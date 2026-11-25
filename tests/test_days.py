from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from reststroke.utils.days import start_of_day


def _utc(*args):
    return datetime(*args, tzinfo=UTC)


def test_the_day_starts_at_midnight_in_winter():
    start = start_of_day(_utc(2026, 1, 15, 12))
    assert timezone.is_aware(start)
    assert start == _utc(2026, 1, 14, 23)


def test_the_day_starts_at_midnight_in_summer():
    start = start_of_day(_utc(2026, 7, 15, 12))
    assert timezone.is_aware(start)
    assert start == _utc(2026, 7, 14, 22)


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        pytest.param(_utc(2026, 3, 29, 10), _utc(2026, 3, 28, 23), id="spring"),
        pytest.param(_utc(2026, 10, 25, 10), _utc(2026, 10, 24, 22), id="autumn"),
    ],
)
def test_the_day_of_a_time_change(moment, expected):
    start = start_of_day(moment)
    assert timezone.is_aware(start)
    assert start == expected


@pytest.mark.parametrize(
    ("moment", "expected"),
    [
        pytest.param(
            _utc(2026, 1, 15, 22, 59, 59), _utc(2026, 1, 14, 23), id="last second"
        ),
        pytest.param(_utc(2026, 1, 15, 23), _utc(2026, 1, 15, 23), id="midnight"),
    ],
)
def test_a_moment_near_midnight_stays_in_its_day(moment, expected):
    start = start_of_day(moment)
    assert timezone.is_aware(start)
    assert start == expected


def test_the_day_follows_the_default_time_zone_not_the_current_one():
    with timezone.override("UTC"):
        start = start_of_day(_utc(2026, 1, 15, 23, 30))
    assert timezone.is_aware(start)
    assert start == _utc(2026, 1, 15, 23)


def test_the_day_follows_the_time_zone_of_the_host(monkeypatch):
    monkeypatch.setattr(
        timezone, "get_default_timezone", lambda: ZoneInfo("America/New_York")
    )
    start = start_of_day(_utc(2026, 1, 15, 12))
    assert timezone.is_aware(start)
    assert start == _utc(2026, 1, 15, 5)
