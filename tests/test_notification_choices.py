"""The notification choice of each person: the function, the rule and the form."""

import pytest
from django.contrib.auth.models import Group
from django.utils.translation import override
from test_reason_labels import stored_codes
from tools import person, superuser

from reststroke.calls.decisions import PERSON_REASONS
from reststroke.models import NotificationChoice, TeamManager
from reststroke.pages.notification_choice import NotificationChoiceForm
from reststroke.rights import persons_with_choices_for
from reststroke.signals import (
    EVENT_CALL_WAITING,
    persons_wanting,
    refusal_codes,
    refused_event,
)

pytestmark = pytest.mark.django_db

DEADLINE = refused_event("deadline_passed")
OTHER_REFUSAL = refused_event("refused_by_person")


@pytest.mark.parametrize(
    ("event", "wanted"),
    [
        (EVENT_CALL_WAITING, True),
        (DEADLINE, True),
        (OTHER_REFUSAL, False),
    ],
)
def test_a_person_with_no_stored_choice_wants_only_the_default_events(event, wanted):
    ann = person("ann")

    assert (persons_wanting([ann], event) == [ann]) is wanted


@pytest.mark.parametrize(
    ("event", "wanted"),
    [
        (EVENT_CALL_WAITING, False),
        (DEADLINE, True),
    ],
)
def test_a_person_with_a_stored_list_wants_only_its_events(event, wanted):
    ann = person("ann")
    NotificationChoice.objects.create(person=ann, events=[DEADLINE])

    assert (persons_wanting([ann], event) == [ann]) is wanted


def test_an_empty_list_wants_no_event_and_every_event_wants_also_a_new_code():
    none, everything, ann = person("none"), person("everything"), person("ann")
    NotificationChoice.objects.create(person=none, events=[])
    NotificationChoice.objects.create(person=everything, every_event=True)

    assert persons_wanting([none], EVENT_CALL_WAITING) == []
    assert persons_wanting(
        [ann, everything], refused_event("code_of_a_later_version")
    ) == [everything]


def test_a_changed_choice_counts_at_the_next_call_and_the_order_is_kept():
    ann, bob = person("ann"), person("bob")
    assert persons_wanting([bob, ann], EVENT_CALL_WAITING) == [bob, ann]

    NotificationChoice.objects.create(person=bob, events=[])

    assert persons_wanting([bob, ann], EVENT_CALL_WAITING) == [ann]


NOT_A_REFUSAL = {
    # The codes that a person chooses: the event names them "refused_by_person".
    *PERSON_REASONS,
    "above_rights",
    "agent_without_right",
    "already_approved",
    "already_decided",
    "approval_recorded",
    "call_right_from_decision_right",
    "daily_budget_used_up",
    "fingerprint_mismatch",
    "observed_accept",
    "observed_accept_waits",
    "observed_ask",
    "observed_failed",
    "observed_refuse",
    "outcome_failed",
    "outcome_succeeded",
    "outcome_unknown",
    "rule_evaluation_failed",
    "sends_data_out",
    "sign_in_way_not_allowed",
    "superuser_only_call_right",
    "superuser_only_decision",
    "superuser_only_target",
    "value_not_copied",
}


def test_the_refusal_codes_are_the_stored_codes_that_are_not_named_as_no_refusal():
    codes = refusal_codes()

    assert len(set(codes)) == len(codes)
    assert set(codes) == stored_codes() - NOT_A_REFUSAL


def test_a_person_with_a_stored_choice_can_be_removed():
    ann = person("ann")
    NotificationChoice.objects.create(person=ann, every_event=True)

    ann.delete()

    assert NotificationChoice.objects.count() == 0


def names(users):
    return sorted(user.get_username() for user in users)


def test_the_rule_gives_a_reader_themselves_a_manager_their_teams_and_nobody_when_inactive():
    team = Group.objects.create(name="team")
    other = Group.objects.create(name="other")
    reader = person("reader")
    manager = person("manager", groups=[team])
    TeamManager.objects.create(person=manager, group=team)
    person("member", groups=[team])
    person("stranger", groups=[other])
    inactive = person("inactive", is_active=False)
    TeamManager.objects.create(person=inactive, group=team)

    assert names(persons_with_choices_for(reader)) == ["reader"]
    assert names(persons_with_choices_for(manager)) == ["manager", "member"]
    assert names(persons_with_choices_for(inactive)) == []
    assert names(persons_with_choices_for(superuser("root"))) == [
        "inactive",
        "manager",
        "member",
        "reader",
        "root",
        "stranger",
    ]


def test_a_form_with_no_stored_choice_ticks_the_default_and_a_save_and_a_reopen_keep_it():
    ann = person("ann")
    with override("en"):
        form = NotificationChoiceForm(ann)

    boxes = form.waiting_fields() + form.refusal_fields()
    ticked = [field.name for field in boxes if form.initial[field.name]]
    assert ticked == ["call_waiting", "call_deadline_near", "refused_deadline_passed"]
    assert form["every_event"].initial is False
    assert boxes[0].label == "A call starts to wait"
    assert [f.label for f in boxes[2:4]] == [
        "The deadline of the call has passed",
        "Refused by a person",
    ]

    form = NotificationChoiceForm(
        ann, {"call_waiting": "on", "refused_refused_by_person": "on"}
    )
    assert form.is_valid()
    form.save()

    row = NotificationChoice.objects.get(person=ann)
    assert (row.every_event, row.events) == (
        False,
        [EVENT_CALL_WAITING, OTHER_REFUSAL],
    )
    reopened = NotificationChoiceForm(ann)
    reopened_boxes = reopened.waiting_fields() + reopened.refusal_fields()
    assert [f.name for f in reopened_boxes if reopened.initial[f.name]] == [
        "call_waiting",
        "refused_refused_by_person",
    ]


def test_a_form_with_every_event_ticked_stores_the_flag_and_no_list_and_unticking_it_undoes_it():
    ann = person("ann")
    form = NotificationChoiceForm(ann, {"every_event": "on", "call_waiting": "on"})
    assert form.is_valid()
    form.save()
    row = NotificationChoice.objects.get(person=ann)
    assert (row.every_event, row.events) == (True, [])

    form = NotificationChoiceForm(ann, {})
    assert form.is_valid()
    form.save()
    row = NotificationChoice.objects.get(person=ann)
    assert (row.every_event, row.events) == (False, [])
    assert NotificationChoice.objects.count() == 1
