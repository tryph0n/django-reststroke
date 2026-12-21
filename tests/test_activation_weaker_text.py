"""A text that can lower what a rule asks for needs a superuser to activate it.

A rule asks for a sensitivity level (#670) and for a number of approvals (#674).
"""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.contrib.messages import get_messages
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext
from rules import (
    activate,
    hidden_inputs,
    propose,
    rule_in_force,
    text_in_force,
    waiting_author,
    waiting_text,
)
from tools import (
    RULE_PERMISSIONS,
    allow_decisions,
    client_of,
    person,
    search_tool,
    staff,
    superuser,
)

from reststroke.admin.rules import _ACTIVATION_MESSAGES
from reststroke.models import KindOfWork, Rule, RuleActivation, RuleText
from reststroke.rules.activations import (
    AUTHOR_CANNOT_ACTIVATE,
    TEXT_CHANGED,
    WEAKER_TEXT_NEEDS_SUPERUSER,
    ActivationRefused,
)

pytestmark = pytest.mark.django_db

ASK = Rule.Effect.ASK
LEVEL_2 = {"effect": ASK, "argument": "query", "value": "été", "level": 2}
TWO_APPROVALS = {**LEVEL_2, "level": 0, "approvals_needed": 2}


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def writer(tool):
    return staff("writer", RULE_PERMISSIONS, right_on=tool)


@pytest.fixture
def second_writer(tool):
    return staff("second-writer", RULE_PERMISSIONS, right_on=tool)


def another_value(field, value):
    """Return a value of ``field`` that differs from ``value``."""
    if field.choices:
        return next(c for c, _ in field.choices if c != value)
    if isinstance(field, models.BooleanField):
        return not value
    if isinstance(field, models.DateField):
        return (value or date(2026, 1, 1)) + timedelta(days=1)
    if isinstance(field, models.DecimalField):
        return (value or Decimal(0)) + 1
    if isinstance(field, models.IntegerField):
        return (value or 0) + 1
    return f"{value}x"


LOWER = {"level": 1, "approvals_needed": 1}
OTHER_FIELDS = [
    name for name in RuleText.text_field_names() if name not in ("kind", *LOWER)
]


def assert_refused_as_weaker(rule, user):
    before = text_in_force(rule)
    waiting = waiting_text(rule)
    author = waiting_author(rule)
    with pytest.raises(ActivationRefused) as refused:
        activate(rule, user)
    assert refused.value.reason_code == WEAKER_TEXT_NEEDS_SUPERUSER
    assert text_in_force(rule) == before
    assert waiting_text(rule) == waiting
    assert waiting_author(rule) == author
    assert not RuleActivation.objects.exists()


@pytest.mark.parametrize(
    ("in_force", "name"),
    [
        *(pytest.param(LEVEL_2, name, id=name) for name in OTHER_FIELDS),
        pytest.param(LEVEL_2, "level", id="level"),
        pytest.param(TWO_APPROVALS, "approvals_needed", id="approvals_needed"),
    ],
)
def test_only_a_superuser_activates_a_text_that_asks_for_less_or_changes_another_field(
    tool, writer, second_writer, in_force, name
):
    rule = rule_in_force(tool, **in_force)
    before = text_in_force(rule)
    if name in LOWER:
        change = {name: LOWER[name]}
    else:
        change = {name: another_value(RuleText._meta.get_field(name), before[name])}
    propose(rule, writer, **{**before, **change})

    assert_refused_as_weaker(rule, second_writer)

    admin = superuser("admin")
    activate(rule, admin)
    assert text_in_force(rule) == {**before, **change}
    assert RuleActivation.objects.get().actor == admin


@pytest.mark.parametrize(
    "change",
    [{"level": 2}, {"level": 3}, {"approvals_needed": 2}, {"kind": "Pay"}],
    ids=["same", "higher-level", "higher-number", "kind"],
)
def test_a_text_that_asks_for_as_much_or_more_activates_as_today(
    tool, writer, second_writer, change
):
    rule = rule_in_force(tool, **LEVEL_2)
    before = text_in_force(rule)
    if "kind" in change:
        change = {"kind": KindOfWork.objects.create(name="Pay")}
    propose(rule, writer, **{**before, **change})

    activate(rule, second_writer)

    assert text_in_force(rule) == {**before, **change}
    assert RuleActivation.objects.get().actor == second_writer


@pytest.mark.parametrize(
    "in_force",
    [
        {**LEVEL_2, "mode": Rule.Mode.OBSERVATION},
        {**LEVEL_2, "level": 0},
    ],
    ids=["observation", "level-0"],
)
def test_a_rule_that_asks_for_no_level_and_one_approval_activates_any_text_as_today(
    tool, writer, second_writer, in_force
):
    rule = rule_in_force(tool, **in_force)
    propose(rule, writer, **{**text_in_force(rule), "value": "other", "level": 0})

    activate(rule, second_writer)

    assert text_in_force(rule)["value"] == "other"


def test_a_rule_with_no_text_in_force_activates_as_today(tool, writer, second_writer):
    rule = Rule.objects.create(tool=tool)
    propose(rule, writer, **LEVEL_2)

    activate(rule, second_writer)

    assert text_in_force(rule)["level"] == 2


def activation_url(rule):
    return reverse("admin:reststroke_rule_activate", args=[rule.pk])


def notice():
    return gettext(
        "This rule gives a sensitivity level or a number of approvals to the "
        "calls that it covers, and this text can lower it, because it changes: "
        "%(fields)s. Only a superuser can activate it."
    )


def test_the_activation_page_names_the_fields_of_a_weaker_text_and_offers_the_button_to_a_superuser_only(
    tool, writer, second_writer
):
    change = {"mode": Rule.Mode.OBSERVATION, "level": 0}
    fields = ["mode", "level"]
    rule = rule_in_force(tool, **LEVEL_2)
    propose(rule, writer, **{**text_in_force(rule), **change})
    labels = ", ".join(
        str(RuleText._meta.get_field(name).verbose_name) for name in fields
    )
    sentence = notice() % {"fields": labels}

    as_writer = client_of(second_writer).get(activation_url(rule)).text
    as_admin = client_of(superuser("admin")).get(activation_url(rule)).text

    assert sentence in as_writer
    assert 'class="default"' not in as_writer
    assert sentence in as_admin
    assert 'class="default"' in as_admin


def test_the_activation_page_of_a_text_that_keeps_the_level_has_no_notice_and_a_button(
    tool, writer, second_writer
):
    rule = rule_in_force(tool, **LEVEL_2)
    allow_decisions(person("decider"), tool, 3)
    propose(rule, writer, **{**text_in_force(rule), "level": 3})

    page = client_of(second_writer).get(activation_url(rule)).text

    assert "errornote" not in page
    assert 'class="default"' in page


def test_a_post_of_a_rule_writer_to_the_page_of_a_weaker_text_shows_the_message_and_writes_nothing(
    tool, writer, second_writer
):
    rule = rule_in_force(tool, **LEVEL_2)
    propose(rule, writer, **{**text_in_force(rule), "level": 1})
    sent = hidden_inputs(client_of(superuser("admin")).get(activation_url(rule)).text)
    before = text_in_force(rule)

    response = client_of(second_writer).post(activation_url(rule), sent)

    assert response.status_code == 302
    assert [str(m) for m in get_messages(response.wsgi_request)] == [
        str(_ACTIVATION_MESSAGES[WEAKER_TEXT_NEEDS_SUPERUSER])
    ]
    assert text_in_force(rule) == before
    assert waiting_text(rule)["level"] == 1
    assert not RuleActivation.objects.exists()


@pytest.mark.parametrize(
    ("who", "seen", "code"),
    [
        pytest.param("writer", {}, AUTHOR_CANNOT_ACTIVATE, id="author"),
        pytest.param(
            "second_writer", {"value": "other"}, TEXT_CHANGED, id="text-changed"
        ),
    ],
)
def test_a_weaker_text_keeps_the_earlier_refusals(
    request, tool, writer, second_writer, who, seen, code
):
    rule = rule_in_force(tool, **LEVEL_2)
    propose(rule, writer, **{**text_in_force(rule), "level": 1})

    with pytest.raises(ActivationRefused) as refused:
        activate(rule, request.getfixturevalue(who), **seen)

    assert refused.value.reason_code == code


def test_a_level_that_came_into_force_after_the_rule_was_read_still_needs_a_superuser(
    tool, writer, second_writer
):
    rule = rule_in_force(tool, **{**LEVEL_2, "level": 0})
    read = Rule.objects.select_related("in_force").get(pk=rule.pk)
    lower = {**text_in_force(rule), "value": "other"}
    propose(rule, writer, **LEVEL_2)
    activate(rule, second_writer)
    propose(rule, writer, **lower)

    with pytest.raises(ActivationRefused) as refused:
        activate(read, second_writer)

    assert refused.value.reason_code == WEAKER_TEXT_NEEDS_SUPERUSER
