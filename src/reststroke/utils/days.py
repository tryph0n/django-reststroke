"""Days in the time zone of the host."""

from datetime import date, datetime, time, tzinfo

from django.utils import timezone


def day_of(moment: datetime) -> date:
    """Return the day of ``moment`` in the default time zone (``TIME_ZONE``)."""
    return timezone.localtime(moment, timezone.get_default_timezone()).date()


def has_ended(end_date: date | None, day: date) -> bool:
    """Return whether ``day`` is after ``end_date``; no end date never ends.

    The end date is included: on that day the check still passes.
    """
    return end_date is not None and day > end_date


def start_of_day(moment: datetime) -> datetime:
    """Return midnight of the day of ``moment`` in the default time zone (``TIME_ZONE``)."""
    return midnight_of(day_of(moment))


def midnight_of(day: date, zone: tzinfo | None = None) -> datetime:
    """Return midnight at the start of ``day``.

    Args:
        day: The day.
        zone: The time zone of the day; the default one (``TIME_ZONE``) when empty.
    """
    return datetime.combine(
        day, time.min, tzinfo=zone or timezone.get_default_timezone()
    )
