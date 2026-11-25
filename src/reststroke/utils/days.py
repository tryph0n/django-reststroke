"""Start of a day in the time zone of the host."""

from datetime import datetime, time

from django.utils import timezone


def start_of_day(moment: datetime) -> datetime:
    """Return midnight of the day of ``moment`` in the default time zone (``TIME_ZONE``)."""
    zone = timezone.get_default_timezone()
    day = timezone.localtime(moment, zone).date()
    return datetime.combine(day, time.min, tzinfo=zone)
