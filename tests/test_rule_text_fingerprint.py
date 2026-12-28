"""The fingerprint and the view of the waiting text that an activation page shows."""

from datetime import date
from decimal import Decimal

import pytest
from rules import waiting_rule
from tools import RULE_PERMISSIONS, search_tool, staff

from reststroke.models import KindOfWork, Rule, RuleText, WaitingRuleText
from reststroke.utils.decimals import plain_decimal
from reststroke.utils.fingerprint import rule_text_fingerprint

pytestmark = pytest.mark.django_db

HIDDEN = "\u202e"
ESCAPE = "\\u202e"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def author(tool):
    return staff("author", RULE_PERMISSIONS, right_on=tool)


@pytest.mark.parametrize(
    "bound",
    [Decimal(100), Decimal("100.0000000000"), 100, "100", Decimal("0E-10")],
    ids=repr,
)
def test_a_text_has_the_same_fingerprint_just_saved_and_read_from_the_database(
    tool, author, bound
):
    rule = waiting_rule(
        tool,
        author,
        comparison=Rule.Comparison.AT_LEAST,
        argument="quantity",
        lower_bound=bound,
        start_date=date(2026, 7, 10),
        kind=KindOfWork.objects.create(name="Pay"),
    )
    just_saved = rule.waiting.text_fingerprint()

    assert WaitingRuleText.objects.get(rule=rule).text_fingerprint() == just_saved


def test_two_bounds_that_differ_at_the_last_digit_have_two_fingerprints(tool, author):
    low = Decimal("1234567890123456789.0123456789")
    high = Decimal("1234567890123456789.0123456788")
    rule = waiting_rule(tool, author, lower_bound=low)
    first = WaitingRuleText.objects.get(rule=rule).text_fingerprint()

    WaitingRuleText.objects.filter(rule=rule).update(lower_bound=high)

    assert WaitingRuleText.objects.get(rule=rule).text_fingerprint() != first


@pytest.mark.parametrize(
    ("value", "plain"),
    [
        (Decimal("100.0000000000"), "100"),
        (Decimal("1.50"), "1.5"),
        (Decimal("0E-10"), "0"),
        (Decimal("-0.0"), "0"),
        (Decimal("1E+3"), "1000"),
        (Decimal("1234567890123456789.0123456789"), "1234567890123456789.0123456789"),
    ],
)
def test_a_decimal_is_written_as_plain_digits_with_no_rounding(value, plain):
    assert plain_decimal(value) == plain


def test_a_field_of_a_type_with_no_fingerprint_raises_and_is_never_left_out():
    with pytest.raises(TypeError):
        rule_text_fingerprint({"effect": "accept", "extra": object()})


@pytest.mark.parametrize("name", ["argument", "value", "kind"])
def test_a_hidden_character_is_visible_in_what_the_text_gives_to_a_page(
    tool, author, name
):
    text = {"argument": "query", "value": "x", "kind": None}
    text[name] = (
        KindOfWork.objects.create(name=f"Pay{HIDDEN}")
        if name == "kind"
        else f"w{HIDDEN}"
    )
    rule = waiting_rule(tool, author, **text)

    view = WaitingRuleText.objects.get(rule=rule).text_view()

    assert view[name].endswith(ESCAPE)
    assert HIDDEN not in view[name]


def test_the_view_has_each_field_of_the_text(tool, author):
    rule = waiting_rule(tool, author, start_date=date(2026, 7, 10))

    view = WaitingRuleText.objects.get(rule=rule).text_view()

    assert set(view) == set(RuleText.text_field_names())
    assert view["start_date"] == "2026-07-10"


def test_a_value_that_is_not_yet_of_the_type_of_its_field_gives_the_fingerprint_of_the_typed_one(
    tool, author
):
    rule = waiting_rule(tool, author, daily_budget=5, negated=True, lower_bound=1.5)
    typed = rule.waiting.text_fingerprint()
    untyped = WaitingRuleText(
        rule=rule,
        **{
            **{n: getattr(rule.waiting, n) for n in RuleText.text_field_names()},
            "daily_budget": "5",
            "negated": 1,
            "lower_bound": Decimal("1.5000000000"),
        },
    )

    assert untyped.text_fingerprint() == typed
