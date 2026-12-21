"""The notice of the activation page on a number of approvals (#675)."""

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils.translation import gettext, ngettext
from rules import activate, waiting_rule
from test_level_notices import superuser_notice
from tools import (
    RULE_PERMISSIONS,
    client_of,
    person,
    search_tool,
    staff,
    superuser,
)

from reststroke.models import DecisionRight, Rule

pytestmark = pytest.mark.django_db

ASK_3 = {
    "effect": Rule.Effect.ASK,
    "argument": "query",
    "value": "été",
    "approvals_needed": 3,
}


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def activator(tool):
    return staff("activator", RULE_PERMISSIONS, right_on=tool)


def notice(persons, approvals):
    if persons == 0:
        return gettext(
            "The calls that this text covers need %(approvals)s approvals, but no "
            "person may decide them (superusers not counted): unless superusers "
            "give the missing approvals, they wait until their deadline. This is "
            "a notice: it blocks nothing."
        ) % {"approvals": approvals}
    return ngettext(
        "The calls that this text covers need %(approvals)s approvals, but only "
        "%(persons)s person may decide them (superusers not counted): unless "
        "superusers give the missing approvals, they wait until their deadline. "
        "A person who is in several groups counts once. This is a notice: it "
        "blocks nothing.",
        "The calls that this text covers need %(approvals)s approvals, but only "
        "%(persons)s persons may decide them (superusers not counted): unless "
        "superusers give the missing approvals, they wait until their deadline. "
        "A person who is in several groups counts once. This is a notice: it "
        "blocks nothing.",
        persons,
    ) % {"persons": persons, "approvals": approvals}


def says_too_few(page):
    return any(
        notice(persons, approvals) in page
        for persons in range(5)
        for approvals in range(2, 5)
    )


def decide_group(tool, name, members=(), level=0):
    group = Group.objects.create(name=name)
    DecisionRight.objects.create(tool=tool, group=group, level=level)
    for member in members:
        member.groups.add(group)
    return group


def page_of(rule, user):
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])
    return client_of(user).get(url).text


def test_the_page_says_when_fewer_persons_than_approvals_may_decide(tool, activator):
    decide_group(tool, "deciders", [person("one"), person("two")])
    rule = waiting_rule(tool, **ASK_3)

    page = page_of(rule, activator)

    assert notice(2, 3) in page
    activate(rule, activator)
    rule.refresh_from_db()
    assert rule.in_force.approvals_needed == 3


def test_the_page_names_no_person_when_a_right_has_no_member(tool, activator):
    decide_group(tool, "empty")

    page = page_of(waiting_rule(tool, **ASK_3), activator)

    assert notice(0, 3) in page


def test_the_page_says_nothing_when_as_many_persons_as_approvals_may_decide(
    tool, activator
):
    decide_group(tool, "deciders", [person("one"), person("two"), person("three")])

    page = page_of(waiting_rule(tool, **ASK_3), activator)

    assert not says_too_few(page)


def test_a_superuser_an_inactive_member_and_a_second_group_do_not_add_persons(
    tool, activator
):
    first = person("first")
    gone = person("gone", is_active=False)
    boss = superuser("boss")
    decide_group(tool, "a", [first, gone, boss])
    decide_group(tool, "b", [first, person("second")])

    page = page_of(waiting_rule(tool, **ASK_3), activator)

    assert notice(2, 3) in page


def test_only_the_rights_that_cover_the_level_of_the_text_count(tool, activator):
    decide_group(tool, "low", [person("low-one"), person("low-two")], level=0)
    decide_group(tool, "high", [person("high-one")], level=2)
    rule = waiting_rule(tool, **ASK_3, level=2)

    page = page_of(rule, activator)

    assert notice(1, 3) in page
    assert superuser_notice(2) not in page


def test_the_tool_that_needs_more_approvals_than_the_text_sets_the_number(
    tool, activator
):
    tool.approvals_needed = 4
    tool.save()
    decide_group(tool, "deciders", [person("one"), person("two"), person("three")])

    page = page_of(waiting_rule(tool, **{**ASK_3, "approvals_needed": 2}), activator)

    assert notice(3, 4) in page


def test_only_the_superuser_notice_shows_when_no_right_covers_the_level(
    tool, activator
):
    decide_group(tool, "low", [person("one")], level=0)

    page = page_of(waiting_rule(tool, **ASK_3, level=2), activator)

    assert superuser_notice(2) in page
    assert not says_too_few(page)


@pytest.mark.parametrize(
    "waiting",
    [
        pytest.param({"approvals_needed": 1}, id="one-approval"),
        pytest.param({"mode": Rule.Mode.OBSERVATION}, id="observation"),
    ],
)
def test_the_page_says_nothing_for_a_text_of_one_approval_or_in_observation(
    tool, activator, waiting
):
    decide_group(tool, "deciders", [person("one")])

    page = page_of(waiting_rule(tool, **{**ASK_3, **waiting}), activator)

    assert not says_too_few(page)
