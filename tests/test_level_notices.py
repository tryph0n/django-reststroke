"""The notices on the levels: the activation page and the page of a right (#673)."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from rules import activate, propose, rule_in_force, waiting_rule
from tools import (
    RULE_PERMISSIONS,
    allow_decisions,
    client_of,
    search_tool,
    staff,
    superuser,
)

from reststroke.models import DecisionRight, Rule, Tool
from reststroke.rules.in_force import levels_given
from reststroke.utils.days import day_of

pytestmark = pytest.mark.django_db

ASK = Rule.Effect.ASK
DAY = timedelta(days=1)
DATES = ("start_date", "end_date")
ASK_2 = {"effect": ASK, "argument": "query", "value": "été", "level": 2}


def today():
    return day_of(timezone.now())


def dated(text):
    """Return ``text`` with its start and end dates given in days from today."""
    return {
        field: today() + value * DAY if field in DATES else value
        for field, value in text.items()
    }


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def writer(tool):
    return staff("writer", RULE_PERMISSIONS, right_on=tool)


@pytest.fixture
def activator(tool):
    return staff("activator", RULE_PERMISSIONS, right_on=tool)


def superuser_notice(level):
    return gettext(
        "No right to decide on this tool covers the level %(level)s: once this "
        "text is active, only a superuser can decide the calls that it covers, "
        "and they wait until a superuser decides them or their deadline passes. A "
        "right counts even if its group has no member. "
        "This is a notice: it blocks nothing."
    ) % {"level": level}


def activation_page(rule, user):
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])
    return client_of(user).get(url).text


@pytest.mark.parametrize(
    ("rights", "waiting", "notice"),
    [
        pytest.param([0, 1], ASK_2, True, id="rights-below"),
        pytest.param([], ASK_2, True, id="no-right"),
        pytest.param([2], ASK_2, False, id="right-at-the-level"),
        pytest.param([3], ASK_2, False, id="right-above"),
        pytest.param([0, 1], {**ASK_2, "level": 0}, False, id="level-0"),
        pytest.param(
            [0, 1], {**ASK_2, "mode": Rule.Mode.OBSERVATION}, False, id="observation"
        ),
        pytest.param([0, 1], {**ASK_2, "end_date": -1}, False, id="ended"),
        pytest.param([0, 1], {**ASK_2, "end_date": 0}, True, id="last-day-today"),
        pytest.param([0, 1], {**ASK_2, "start_date": 1}, True, id="starts-later"),
        pytest.param(
            [0, 1],
            {**ASK_2, "effect": Rule.Effect.REFUSE, "level": 0},
            False,
            id="not-ask",
        ),
    ],
)
def test_the_activation_page_says_when_no_right_covers_the_level_of_the_text(
    tool, writer, activator, rights, waiting, notice
):
    rule = waiting_rule(tool, author=writer, **dated(waiting))
    for number, level in enumerate(rights):
        allow_decisions(staff(f"decider-{number}"), tool, level)

    page = activation_page(rule, activator)

    assert (superuser_notice(2) in page) is notice
    activate(rule, activator)
    rule.refresh_from_db()
    assert rule.in_force.level == waiting["level"]


def test_a_right_on_another_tool_does_not_cover_the_level_of_the_text(
    tool, writer, activator
):
    other = Tool.objects.create(server="docs", name="other")
    allow_decisions(staff("decider"), other, 5)
    rule = waiting_rule(tool, author=writer, **ASK_2)

    assert superuser_notice(2) in activation_page(rule, activator)


def test_the_notice_names_the_level_of_the_waiting_text_not_the_one_in_force(
    tool, writer
):
    rule = rule_in_force(tool, **{**ASK_2, "level": 1})
    allow_decisions(staff("decider"), tool, 1)
    propose(rule, writer, **{**ASK_2, "level": 3})

    page = activation_page(rule, superuser("admin"))

    assert superuser_notice(3) in page
    assert superuser_notice(1) not in page


@pytest.mark.parametrize(
    ("texts", "levels"),
    [
        pytest.param([ASK_2, {**ASK_2, "level": 1}, ASK_2], [1, 2], id="sorted-once"),
        pytest.param([{**ASK_2, "end_date": -1}], [], id="ended"),
        pytest.param([{**ASK_2, "start_date": 1}], [], id="not-yet"),
        pytest.param([{**ASK_2, "end_date": 0}], [2], id="last-day-today"),
        pytest.param([{**ASK_2, "start_date": 0}], [2], id="first-day-today"),
        pytest.param([{**ASK_2, "level": 0}], [], id="level-0"),
        pytest.param([{**ASK_2, "mode": Rule.Mode.OBSERVATION}], [], id="observation"),
        pytest.param(
            [{"effect": Rule.Effect.ACCEPT, "argument": "query", "value": "x"}],
            [],
            id="accept",
        ),
        pytest.param([], [], id="no-rule"),
    ],
)
def test_the_levels_that_the_rules_in_force_give(tool, texts, levels):
    rules = [rule_in_force(tool, **dated(text)) for text in texts]

    assert levels_given(rules, today()) == levels


def right_page(right):
    url = reverse("admin:reststroke_decisionright_change", args=[right.pk])
    return client_of(superuser("admin")).get(url).text


def right_on(tool):
    return DecisionRight.objects.create(
        tool=tool, group=Group.objects.create(name="deciders")
    )


def test_the_page_of_a_right_shows_the_levels_of_the_rules_in_force_on_its_tool(tool):
    other = Tool.objects.create(server="docs", name="other")
    rule_in_force(tool, **ASK_2)
    rule_in_force(tool, **{**ASK_2, "level": 1})
    rule_in_force(tool, **{**ASK_2, "level": 4, "mode": Rule.Mode.OBSERVATION})
    waiting_rule(tool, **{**ASK_2, "level": 5})
    rule_in_force(other, **{**ASK_2, "level": 6})
    rule_in_force(tool, **dated({**ASK_2, "level": 7, "end_date": -1}))
    rule_in_force(tool, **dated({**ASK_2, "level": 8, "start_date": 1}))
    rule_in_force(tool, **dated({**ASK_2, "level": 3, "end_date": 0}))

    page = right_page(right_on(tool))

    assert '<div class="readonly">1, 2, 3</div>' in page


def test_the_page_of_a_right_says_when_no_rule_in_force_gives_a_level(tool):
    waiting_rule(tool, **ASK_2)

    page = right_page(right_on(tool))

    assert gettext("No rule in force on this tool gives a level.") in page


def test_the_add_page_of_a_right_has_no_levels_line():
    url = reverse("admin:reststroke_decisionright_add")

    page = client_of(superuser("admin")).get(url).text

    assert gettext("Levels of the rules in force") not in page
