"""The form of the notification choice of a person, for the admin and the inbox (#505)."""

from django import forms
from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext, gettext_lazy

from reststroke.models import NotificationChoice
from reststroke.pages.reasons import reason_label
from reststroke.signals import (
    DEFAULT_EVENTS,
    EVENT_CALL_WAITING,
    EVENT_DEADLINE_NEAR,
    refusal_codes,
    refused_event,
)

EVERY_EVENT_FIELD = "every_event"
_REFUSED_PREFIX = "refused_"


def _event_fields() -> dict[str, tuple[str, str]]:
    """Return the field name, the event and the label of each box, in order."""
    fields = {
        "call_waiting": (EVENT_CALL_WAITING, gettext("A call starts to wait")),
        "call_deadline_near": (
            EVENT_DEADLINE_NEAR,
            gettext("The deadline of a waiting call is near"),
        ),
    }
    for code in refusal_codes():
        fields[_REFUSED_PREFIX + code] = (refused_event(code), reason_label(code))
    return fields


class NotificationChoiceForm(forms.Form):
    """The choice of one person: "every event", or one box for each event.

    The boxes are a call that starts to wait, the reminder, and each code of
    ``reststroke.signals.refusal_codes()`` with its label. A person with no
    stored choice gets the default (``DEFAULT_EVENTS``) ticked. The caller gives
    the person after the rule ``reststroke.rights.persons_with_choices_for()``.
    ``save()`` stores one row for the person: with "every event" ticked it
    stores no list, else the list of the ticked boxes, empty when none is.
    """

    every_event = forms.BooleanField(
        required=False, label=gettext_lazy("Every event, also a later one")
    )

    def __init__(self, person: AbstractUser, *args: object, **kwargs: object) -> None:
        """Build the boxes and set the stored choice, or the default, as initial."""
        super().__init__(*args, **kwargs)
        self.person = person
        self._events = {}
        for name, (event, label) in _event_fields().items():
            self.fields[name] = forms.BooleanField(required=False, label=label)
            self._events[name] = event
        stored = NotificationChoice.objects.filter(person=person).first()
        if stored is None:
            ticked, every_event = DEFAULT_EVENTS, False
        else:
            ticked, every_event = set(stored.events), stored.every_event
        self.initial[EVERY_EVENT_FIELD] = every_event
        for name, event in self._events.items():
            self.initial[name] = event in ticked

    def event_fields(self) -> list[forms.BoundField]:
        """Return the bound boxes of the events, in order, without "every event"."""
        return [self[name] for name in self._events]

    def save(self) -> NotificationChoice:
        """Store the choice of the person and return its row."""
        every_event = self.cleaned_data[EVERY_EVENT_FIELD]
        events = (
            []
            if every_event
            else [
                event for name, event in self._events.items() if self.cleaned_data[name]
            ]
        )
        choice, _ = NotificationChoice.objects.update_or_create(
            person=self.person,
            defaults={"every_event": every_event, "events": events},
        )
        return choice
