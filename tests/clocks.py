"""Days and readings of the clock for tests of the end date of a key."""

from datetime import datetime
from zoneinfo import ZoneInfo

PARIS = ZoneInfo("Europe/Paris")


def paris(day, hour, minute=0, second=0):
    """Return a moment of June 2026 in Paris."""
    return datetime(2026, 6, day, hour, minute, second, tzinfo=PARIS)
