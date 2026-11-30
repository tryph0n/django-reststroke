"""Days in the time zone of the host."""

from datetime import date, datetime, time

from django.utils import timezone


def day_of(moment: datetime) -> date:
    """Return the day of ``moment`` in the default time zone (``TIME_ZONE``)."""
    return timezone.localtime(moment, timezone.get_default_timezone()).date()


def start_of_day(moment: datetime) -> datetime:
    """Return midnight of the day of ``moment`` in the default time zone (``TIME_ZONE``)."""
    return datetime.combine(
        day_of(moment), time.min, tzinfo=timezone.get_default_timezone()
    )
