"""The form of the notification choice of a person, for the admin and the inbox."""

from dataclasses import dataclass

from django import forms
from django.contrib.auth.models import AbstractUser
from django.utils.functional import Promise
from django.utils.translation import gettext, pgettext_lazy

from reststroke.models import NotificationChoice
from reststroke.pages.notification_reasons import ALONE, GROUPS, SHORT_TEXTS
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


def fold_groups(ticked: dict[str, bool]) -> dict[str, bool]:
    """Return the boxes as the page shows them, with one box for each group.

    ``ticked`` maps each field name of ``event_fields()`` to its state. A group
    with all its reasons chosen shows its own box ticked and the boxes inside
    not ticked, so that to untick the group removes them all, with no
    JavaScript. A group with some reasons keeps them ticked and its own box not.
    """
    shown = dict(ticked)
    for group in GROUPS:
        names = [_REFUSED_PREFIX + code for code in group.codes]
        everything = all(ticked[name] for name in names)
        shown[group.field] = everything
        if everything:
            shown.update(dict.fromkeys(names, False))
    return shown


def unfold_groups(boxes: dict[str, bool]) -> dict[str, bool]:
    """Return the state of each field of ``event_fields()`` from the page's boxes.

    A group box that is ticked means each reason of the group, whatever its
    boxes inside say.
    """
    chosen = {name: boxes[name] for name in event_fields()}
    for group in GROUPS:
        if boxes[group.field]:
            chosen.update(
                dict.fromkeys((_REFUSED_PREFIX + c for c in group.codes), True)
            )
    return chosen


@dataclass(frozen=True)
class GroupBoxes:
    """One group of reasons as the template draws it.

    Attributes:
        box: The bound box that chooses every reason of the group.
        hint: The line under the title that fits each reason.
        boxes: The bound box of each reason, in order.
        open: True when some reasons are chosen one by one, so the group opens.
    """

    box: forms.BoundField
    hint: Promise
    boxes: list[forms.BoundField]
    open: bool


class NotificationChoiceForm(forms.Form):
    """The choice of one person: "every event", or one box for each event.

    The boxes are a call that waits, the reminder, the three refusals that stand
    alone and one box for each group of ``notification_reasons.GROUPS``, with
    one box inside it for each reason of ``reststroke.signals.refusal_codes()``.
    The texts are the short ones of the page. A person with no stored choice gets
    the default (``DEFAULT_EVENTS``) ticked. The caller gives the person after the
    rule ``reststroke.rights.persons_with_choices_for()``. ``fold_groups()`` and
    ``unfold_groups()`` say how a group shows and how it saves. ``save()`` stores
    one row for the person: with "every event" ticked it stores no list, else the
    list of the ticked boxes, empty when none is.
    """

    every_event = forms.BooleanField(
        required=False,
        label=pgettext_lazy("notification", "Everything, even what is added later"),
    )

    def __init__(
        self,
        person: AbstractUser,
        *args: object,
        own: bool = True,
        **kwargs: object,
    ) -> None:
        """Build the boxes and set the stored choice, or the default, as initial.

        Args:
            person: The person whose choice the form sets.
            *args: The arguments of ``forms.Form``, for example the posted data.
            **kwargs: The keyword arguments of ``forms.Form``.
            own: False when another person sets it: the first text then speaks of
                "their decision".
        """
        super().__init__(*args, **kwargs)
        self.person = person
        boxes = event_boxes()
        for name in boxes:
            if name.startswith(_REFUSED_PREFIX):
                boxes[name].label = SHORT_TEXTS[name.removeprefix(_REFUSED_PREFIX)]
        boxes["call_waiting"].label = (
            pgettext_lazy("notification", "A call waits for your decision")
            if own
            else pgettext_lazy("notification", "A call waits for their decision")
        )
        boxes["call_deadline_near"].label = pgettext_lazy(
            "notification", "Its deadline is near"
        )
        for group in GROUPS:
            boxes[group.field] = forms.BooleanField(required=False, label=group.title)
        self.fields.update(boxes)
        self._event_names = list(event_fields())
        stored = NotificationChoice.objects.filter(person=person).first()
        self.initial[EVERY_EVENT_FIELD] = stored is not None and stored.every_event
        self.initial.update(fold_groups(initial_boxes(stored)))

    def single_fields(self) -> list[forms.BoundField]:
        """Return the boxes that stand alone, in order: two for a call, three refusals."""
        alone = [_REFUSED_PREFIX + code for code in ALONE]
        names = [n for n in self._event_names if not n.startswith(_REFUSED_PREFIX)]
        return [self[name] for name in names + alone]

    def groups(self) -> list[GroupBoxes]:
        """Return the groups of reasons, in order, each with its boxes inside."""
        shown = []
        for group in GROUPS:
            inside = [self[_REFUSED_PREFIX + code] for code in group.codes]
            shown.append(
                GroupBoxes(
                    box=self[group.field],
                    hint=group.hint,
                    boxes=inside,
                    open=any(box.value() for box in inside),
                )
            )
        return shown

    def save(self) -> NotificationChoice:
        """Store the choice of the person and return its row."""
        every_event = self.cleaned_data[EVERY_EVENT_FIELD]
        chosen = unfold_groups(
            {
                name: self.cleaned_data[name]
                for name in self.fields
                if name != EVERY_EVENT_FIELD
            }
        )
        events = chosen_events(every_event, chosen)
        choice, _ = NotificationChoice.objects.update_or_create(
            person=self.person,
            defaults={"every_event": every_event, "events": events},
        )
        return choice
