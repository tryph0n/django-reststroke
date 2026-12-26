"""The form of the notification choice of a person, for the admin and the inbox."""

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


def event_fields() -> dict[str, tuple[str, str]]:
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


def event_boxes() -> dict[str, forms.BooleanField]:
    """Return a new unticked box, labelled, for each event of ``event_fields()``."""
    return {
        name: forms.BooleanField(required=False, label=label)
        for name, (_, label) in event_fields().items()
    }


def initial_boxes(stored: NotificationChoice | None) -> dict[str, bool]:
    """Return which box is ticked, by field name: the stored list, else the default."""
    ticked = DEFAULT_EVENTS if stored is None else set(stored.events)
    return {name: event in ticked for name, (event, _) in event_fields().items()}


def chosen_events(every_event: bool, boxes: dict[str, bool]) -> list[str]:
    """Return the list to store: empty with "every event", else the ticked events."""
    if every_event:
        return []
    fields = event_fields()
    return [fields[name][0] for name, ticked in boxes.items() if ticked]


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
        boxes = event_boxes()
        self.fields.update(boxes)
        self._names = list(boxes)
        stored = NotificationChoice.objects.filter(person=person).first()
        self.initial[EVERY_EVENT_FIELD] = stored is not None and stored.every_event
        self.initial.update(initial_boxes(stored))

    def event_fields(self) -> list[forms.BoundField]:
        """Return the bound boxes of the events, in order, without "every event"."""
        return [self[name] for name in self._names]

    def waiting_fields(self) -> list[forms.BoundField]:
        """Return the bound boxes of the events of a call that waits, in order."""
        return [self[n] for n in self._names if not n.startswith(_REFUSED_PREFIX)]

    def refusal_fields(self) -> list[forms.BoundField]:
        """Return the bound boxes of the refusals, one for each reason, in order."""
        return [self[n] for n in self._names if n.startswith(_REFUSED_PREFIX)]

    def save(self) -> NotificationChoice:
        """Store the choice of the person and return its row."""
        every_event = self.cleaned_data[EVERY_EVENT_FIELD]
        events = chosen_events(
            every_event, {name: self.cleaned_data[name] for name in self._names}
        )
        choice, _ = NotificationChoice.objects.update_or_create(
            person=self.person,
            defaults={"every_event": every_event, "events": events},
        )
        return choice
