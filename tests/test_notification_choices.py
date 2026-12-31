"""The notification choice of each person: the function, the rule and the form."""

import pytest
from django.contrib.auth.models import Group
from django.utils.translation import override
from test_reason_labels import stored_codes
from tools import person, superuser

from reststroke.calls.decisions import PERSON_REASONS
from reststroke.models import NotificationChoice, TeamManager
from reststroke.pages.notification_choice import (
    NotificationChoiceForm,
)
from reststroke.pages.notification_reasons import ALONE, GROUPS, SHORT_TEXTS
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

    ticked = [name for name, value in form.initial.items() if value]
    assert ticked == ["call_waiting", "call_deadline_near", "refused_deadline_passed"]
    assert form["every_event"].initial is False
    with override("en"):
        assert [str(f.label) for f in form.single_fields()] == [
            "A call waits for your decision",
            "Its deadline is near",
            "Its deadline passed",
            "A person refused it",
            "A rule refused it",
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
    assert [name for name, value in reopened.initial.items() if value] == [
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


def test_each_refusal_code_stands_alone_or_in_one_group_and_has_a_short_text():
    placed = list(ALONE) + [code for group in GROUPS for code in group.codes]

    assert sorted(placed) == sorted(refusal_codes())
    assert set(SHORT_TEXTS) == set(placed)


def reasons(*groups):
    """Return the stored list that names each reason of the groups."""
    return [refused_event(code) for group in groups for code in group.codes]


AGENT, MALFORMED = GROUPS[0], GROUPS[1]
ONE = AGENT.codes[0]


@pytest.mark.parametrize(
    ("stored", "group_ticked", "inside_ticked", "opens"),
    [
        (reasons(AGENT), True, [], False),
        ([refused_event(ONE)], False, [ONE], True),
        ([], False, [], False),
        (reasons(AGENT)[:-1], False, list(AGENT.codes[:-1]), True),
    ],
)
def test_a_group_shows_ticked_when_all_its_reasons_are_chosen_and_open_when_some_are(
    stored, group_ticked, inside_ticked, opens
):
    ann = person("ann")
    NotificationChoice.objects.create(person=ann, events=stored)

    form = NotificationChoiceForm(ann)

    group = form.groups()[0]
    assert form.initial[AGENT.field] is group_ticked
    assert [
        code for code in AGENT.codes if form.initial["refused_" + code]
    ] == inside_ticked
    assert group.open is opens
    assert [box.name for box in group.boxes] == ["refused_" + c for c in AGENT.codes]


@pytest.mark.parametrize(
    "stored",
    [
        [],
        reasons(AGENT),
        reasons(AGENT, MALFORMED),
        [refused_event(ONE)],
        reasons(AGENT)[:-1] + reasons(MALFORMED),
        [EVENT_CALL_WAITING, DEADLINE, OTHER_REFUSAL],
    ],
)
def test_a_save_with_no_change_keeps_the_stored_choice_also_for_some_reasons_of_a_group(
    stored,
):
    ann = person("ann")
    NotificationChoice.objects.create(person=ann, events=stored)
    page = NotificationChoiceForm(ann)
    posted = {name: "on" for name, value in page.initial.items() if value}

    form = NotificationChoiceForm(ann, posted)
    assert form.is_valid()
    form.save()

    row = NotificationChoice.objects.get(person=ann)
    assert (row.every_event, set(row.events)) == (False, set(stored))


def test_to_untick_the_box_of_a_group_removes_all_its_reasons_with_no_other_change():
    ann = person("ann")
    NotificationChoice.objects.create(
        person=ann, events=reasons(AGENT, MALFORMED) + [EVENT_CALL_WAITING]
    )
    page = NotificationChoiceForm(ann)
    posted = {name: "on" for name, value in page.initial.items() if value}
    del posted[AGENT.field]

    form = NotificationChoiceForm(ann, posted)
    assert form.is_valid()
    form.save()

    row = NotificationChoice.objects.get(person=ann)
    assert set(row.events) == set(reasons(MALFORMED)) | {EVENT_CALL_WAITING}
    again = NotificationChoiceForm(ann, {**posted, AGENT.field: "on"})
    assert again.is_valid()
    again.save()
    row.refresh_from_db()
    assert set(row.events) == set(reasons(AGENT, MALFORMED)) | {EVENT_CALL_WAITING}


def test_a_ticked_group_box_means_each_reason_of_the_group_whatever_the_boxes_inside():
    ann = person("ann")

    form = NotificationChoiceForm(
        ann, {AGENT.field: "on", "refused_" + AGENT.codes[2]: "on"}
    )
    assert form.is_valid()
    form.save()

    assert set(NotificationChoice.objects.get(person=ann).events) == set(reasons(AGENT))


def test_a_form_shown_again_after_an_error_opens_the_group_of_a_box_posted_ticked():
    ann = person("ann")

    form = NotificationChoiceForm(ann, {"refused_" + ONE: "on"})

    assert [group.open for group in form.groups()] == [True, False, False, False]
