"""The activation page shows what changes first, then what stays, then what is empty."""

from datetime import date

import pytest
from django.urls import reverse
from django.utils import translation
from django.utils.translation import gettext
from rules import propose, rule_in_force, text_in_force
from tools import RULE_PERMISSIONS, client_of, search_tool, staff

from reststroke.models import Rule, RuleText

pytestmark = pytest.mark.django_db

ASK = {
    "effect": Rule.Effect.ASK,
    "argument": "query",
    "value": "été",
    "level": 0,
    "end_date": date(2027, 1, 1),
}
CHANGES = gettext("What changes")
SAME = gettext("What does not change")


def label(name):
    return f'<th scope="row">{RuleText._meta.get_field(name).verbose_name}</th>'


def activation_page(rule, user):
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])
    return client_of(user).get(url).text


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def writer(tool):
    return staff("writer", RULE_PERMISSIONS, right_on=tool)


@pytest.fixture
def activator(tool):
    return staff("activator", RULE_PERMISSIONS, right_on=tool)


def test_each_field_is_on_the_page_once_the_changes_before_the_lines_that_stay(
    tool, writer, activator
):
    rule = rule_in_force(tool, **ASK)
    propose(
        rule,
        writer,
        **{
            **text_in_force(rule),
            "value": "other",
            "end_date": None,
            "daily_budget": 5,
        },
    )

    page = activation_page(rule, activator)

    changes, same = page.index(CHANGES), page.index(SAME)
    assert changes < same
    for name in ("value", "end_date", "daily_budget"):
        assert changes < page.index(label(name)) < same
    for name in ("effect", "argument", "level"):
        assert page.index(label(name)) > same
    emptied = {"start_date", "texts", "kind", "lower_bound", "upper_bound"}
    empty = ", ".join(
        str(RuleText._meta.get_field(name).verbose_name)
        for name in RuleText.text_field_names()
        if name in emptied
    )
    assert gettext("Empty: %(fields)s.") % {"fields": empty} in page
    for name in RuleText.text_field_names():
        assert page.count(label(name)) == (name not in emptied)
    assert "<del>été</del>" in page
    assert "<strong>other</strong>" in page
    assert "<del>2027-01-01</del>" in page or "<del>1 janvier 2027</del>" in page
    assert "<strong>5</strong>" in page
    empty_word = f"<em>{gettext('empty')}</em>"
    assert f"{label('end_date')}<td><del>" in page
    assert f"</del></td><td>{empty_word}</td>" in page
    assert f"{label('daily_budget')}<td>{empty_word}</td><td><strong>5" in page


def test_a_text_that_changes_nothing_has_no_title_about_a_change(
    tool, writer, activator
):
    rule = rule_in_force(tool, **ASK)
    propose(rule, writer, **text_in_force(rule))

    page = activation_page(rule, activator)

    assert CHANGES not in page
    assert SAME in page


def test_a_rule_with_no_text_in_force_shows_its_values_with_no_title_about_a_change(
    tool, writer, activator
):
    rule = Rule.objects.create(tool=tool)
    propose(rule, writer, **ASK)

    page = activation_page(rule, activator)

    assert CHANGES not in page
    assert SAME not in page
    assert gettext("If you activate") in page
    assert "<td>été</td>" in page
    assert page.count(label("value")) == 1
    assert label("texts") not in page


@pytest.mark.parametrize(
    ("comparison", "english", "french"),
    [
        (RuleText.Comparison.EXACT, "Is exactly", "Est exactement"),
        (RuleText.Comparison.ENDS_WITH, "Ends with", "Finit par"),
        (RuleText.Comparison.AT_MOST, "Is at most", "Est au plus"),
        (RuleText.Comparison.AT_LEAST, "Is at least", "Est au moins"),
        (RuleText.Comparison.BETWEEN, "Is between", "Est entre"),
    ],
)
def test_a_comparison_has_the_same_short_label_in_both_languages(
    comparison, english, french
):
    with translation.override("en"):
        assert str(comparison.label) == english
    with translation.override("fr"):
        assert str(comparison.label) == french
