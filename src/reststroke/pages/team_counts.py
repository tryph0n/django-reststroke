"""The accepted and refused calls of each person of a team, over a period."""

from dataclasses import dataclass
from datetime import date, timedelta

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AbstractUser
from django.db.models import Count, Q, QuerySet
from django.utils.translation import gettext, gettext_lazy

from reststroke.models import Decision
from reststroke.rights import persons_with_visible_counts
from reststroke.utils.days import midnight_of


def counts_enabled() -> bool:
    """Return whether the setting ``RESTSTROKE_DECISION_COUNTS`` is on.

    Only ``True`` turns it on: a text such as ``"False"``, read from an
    environment variable, is true in Python, so any other value is off. The
    setting is read at each call.
    """
    return getattr(settings, "RESTSTROKE_DECISION_COUNTS", False) is True


def counts_visible(reader: AbstractUser) -> bool:
    """Return whether the reader may open the page of the counts.

    The setting is on and the rule ``persons_with_visible_counts()`` gives the
    reader at least one person.
    """
    return counts_enabled() and persons_with_visible_counts(reader).exists()


class PeriodForm(forms.Form):
    """The period of the counts: a first day and a last day, both included."""

    first = forms.DateField(
        label=gettext_lazy("First day"),
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    last = forms.DateField(
        label=gettext_lazy("Last day"),
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def clean(self) -> dict:
        """Refuse a first day after the last day, and the last day of the calendar.

        The end of the period is midnight after the last day, which the calendar
        cannot hold for ``date.max``.
        """
        data = super().clean()
        first, last = data.get("first"), data.get("last")
        if last == date.max:
            raise forms.ValidationError(
                gettext("The last day is too late."), code="too_late"
            )
        if first and last and first > last:
            raise forms.ValidationError(
                gettext("The first day is after the last day."), code="reversed"
            )
        return data


@dataclass(frozen=True)
class PersonCount:
    """One row of the page: a person and what they decided in the period.

    Attributes:
        user: The person.
        accepted: The number of calls that the person accepted.
        refused: The number of calls that the person refused.
    """

    user: AbstractUser
    accepted: int
    refused: int


def count_decisions(reader: AbstractUser, first: date, last: date) -> QuerySet:
    """Return one row for each person with a decision in the period.

    The persons are those that ``persons_with_visible_counts(reader)`` gives.
    The period runs from midnight of ``first`` to midnight after ``last`` in the
    default time zone (``TIME_ZONE``), so every reader gets the same figures,
    whatever the current time zone. A decision by a rule has no person and is not
    counted. Each row is a dict with ``decided_by`` (the pk), ``accepted`` and
    ``refused``, in the order of the user names.
    """
    user_model = get_user_model()
    return (
        Decision.objects.filter(
            decided_by__in=persons_with_visible_counts(reader),
            decided_at__gte=midnight_of(first),
            decided_at__lt=midnight_of(last + timedelta(days=1)),
        )
        .values("decided_by")
        .annotate(
            accepted=Count("pk", filter=Q(outcome=Decision.Outcome.ACCEPTED)),
            refused=Count("pk", filter=Q(outcome=Decision.Outcome.REFUSED)),
        )
        .order_by(f"decided_by__{user_model.USERNAME_FIELD}", "decided_by")
    )


def person_counts(rows: list[dict]) -> list[PersonCount]:
    """Return the rows of ``count_decisions()`` with their users, in one query."""
    users = get_user_model()._default_manager.in_bulk(
        [row["decided_by"] for row in rows]
    )
    return [
        PersonCount(users[row["decided_by"]], row["accepted"], row["refused"])
        for row in rows
    ]
