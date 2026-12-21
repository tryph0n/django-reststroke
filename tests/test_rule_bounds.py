from datetime import date
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from rules import (
    check_waiting_text,
    unsaved_rule,
)
from tools import search_tool

from reststroke.models import Rule
from reststroke.rules.evaluation import evaluate_rules
from reststroke.statuses import CallStatus

AT_MOST = Rule.Comparison.AT_MOST
AT_LEAST = Rule.Comparison.AT_LEAST
BETWEEN = Rule.Comparison.BETWEEN
FAILED = "rule_evaluation_failed"
ONE = Decimal(1)
ZERO = Decimal(0)
MINUS_ONE = Decimal(-1)
TEN = Decimal(10)
TENTH = Decimal("0.1")
THREE_TENTHS = Decimal("0.3")


def answer(comparison, lower, upper, arguments):
    """Return "match", "no match" or "failure" for a "refuse" rule on ``quantity``."""
    rule = unsaved_rule(
        Rule.Effect.REFUSE,
        pk=1,
        argument="quantity",
        comparison=comparison,
        lower_bound=lower,
        upper_bound=upper,
    )
    outcome = evaluate_rules(
        [rule],
        arguments,
        set(),
        date(2026, 7, 10),
        sends_data_out=False,
        to_review=False,
        approvals_needed=1,
    )
    if outcome.status == CallStatus.REFUSED:
        return "match"
    return "failure" if outcome.reason_code == FAILED else "no match"


@pytest.mark.parametrize(
    ("comparison", "lower", "upper", "value", "expected"),
    [
        pytest.param(AT_MOST, None, TEN, 10, "match", id="at most: the bound"),
        pytest.param(AT_MOST, None, TEN, 11, "no match", id="at most: above"),
        pytest.param(AT_MOST, None, TEN, -1000, "match", id="at most: far below"),
        pytest.param(AT_LEAST, ONE, None, 1, "match", id="at least: the bound"),
        pytest.param(AT_LEAST, ONE, None, 0, "no match", id="at least: below"),
        pytest.param(BETWEEN, ONE, TEN, 1, "match", id="between: lower bound"),
        pytest.param(BETWEEN, ONE, TEN, 10, "match", id="between: upper bound"),
        pytest.param(BETWEEN, ONE, TEN, 0, "no match", id="between: below"),
        pytest.param(BETWEEN, ONE, TEN, 11, "no match", id="between: above"),
        pytest.param(BETWEEN, ONE, TEN, 5.5, "match", id="a float inside"),
        pytest.param(BETWEEN, ONE, TEN, 10.5, "no match", id="a float outside"),
        pytest.param(BETWEEN, ONE, TEN, "5.5", "match", id="a text inside"),
        pytest.param(BETWEEN, ONE, TEN, "10.01", "no match", id="a text outside"),
        pytest.param(AT_MOST, None, TEN, 10**5000, "no match", id="a huge integer"),
        pytest.param(AT_MOST, None, TENTH, 0.1, "match", id="a float is its text"),
        pytest.param(AT_MOST, None, TENTH, "0.1", "match", id="the text of 0.1"),
        pytest.param(
            AT_LEAST, THREE_TENTHS, None, 0.3, "match", id="a float at a lower"
        ),
        pytest.param(BETWEEN, ONE, TEN, True, "failure", id="true"),
        pytest.param(BETWEEN, ONE, TEN, None, "failure", id="null"),
        pytest.param(BETWEEN, ONE, TEN, [5], "failure", id="a list"),
        pytest.param(BETWEEN, ONE, TEN, "", "failure", id="an empty text"),
        pytest.param(BETWEEN, ONE, TEN, " 5", "failure", id="a space before"),
        pytest.param(BETWEEN, ONE, TEN, "5 ", "failure", id="a space after"),
        pytest.param(BETWEEN, ONE, TEN, "+5", "failure", id="a plus"),
        pytest.param(BETWEEN, ONE, TEN, "1_0", "failure", id="an underscore"),
        pytest.param(BETWEEN, ONE, TEN, "5e0", "failure", id="an exponent"),
        pytest.param(BETWEEN, ONE, TEN, "٥", "failure", id="a digit not ASCII"),
        pytest.param(BETWEEN, ONE, TEN, "5\n", "failure", id="a final newline"),
        pytest.param(BETWEEN, ONE, TEN, "010", "failure", id="a leading zero"),
        pytest.param(BETWEEN, ONE, TEN, "-01", "failure", id="a leading zero, minus"),
        pytest.param(
            BETWEEN, ONE, TEN, "00.5", "failure", id="two zeros before the point"
        ),
        pytest.param(BETWEEN, ZERO, TEN, "0", "match", id="zero"),
        pytest.param(BETWEEN, MINUS_ONE, ONE, "-0.5", "match", id="minus a half"),
        pytest.param(
            BETWEEN, ONE, TEN, ".5", "failure", id="no digit before the point"
        ),
        pytest.param(BETWEEN, ONE, TEN, "5.", "failure", id="no digit after the point"),
        pytest.param(BETWEEN, ONE, TEN, "NaN", "failure", id="NaN"),
        pytest.param(BETWEEN, ONE, TEN, "Infinity", "failure", id="Infinity"),
        pytest.param(BETWEEN, ONE, TEN, "-Infinity", "failure", id="minus Infinity"),
    ],
)
def test_a_rule_with_bounds_covers_a_number_inside_them_and_fails_on_a_value_that_is_not_one(
    comparison, lower, upper, value, expected
):
    assert answer(comparison, lower, upper, {"quantity": value}) == expected


@pytest.mark.parametrize(
    ("comparison", "effect", "text", "field"),
    [
        pytest.param(
            AT_MOST, "refuse", {"upper_bound": TEN}, "argument", id="argument"
        ),
        pytest.param(
            AT_MOST, "refuse", {"argument": "q"}, "upper_bound", id="no upper"
        ),
        pytest.param(
            AT_LEAST, "refuse", {"argument": "q"}, "lower_bound", id="no lower"
        ),
        pytest.param(
            BETWEEN,
            "refuse",
            {"argument": "q", "lower_bound": TEN, "upper_bound": ONE},
            "lower_bound",
            id="lower above upper",
        ),
        pytest.param(
            AT_MOST,
            "refuse",
            {"argument": "q", "lower_bound": ONE, "upper_bound": TEN},
            "lower_bound",
            id="at most with a lower bound",
        ),
        pytest.param(
            AT_LEAST,
            "refuse",
            {"argument": "q", "lower_bound": ONE, "upper_bound": TEN},
            "upper_bound",
            id="at least with an upper bound",
        ),
        pytest.param(
            "exact",
            "refuse",
            {"argument": "q", "value": "x", "lower_bound": ONE},
            "lower_bound",
            id="exact with a bound",
        ),
        pytest.param(
            "ends_with",
            "refuse",
            {"argument": "q", "texts": "@a", "upper_bound": TEN},
            "upper_bound",
            id="ends with and a bound",
        ),
        pytest.param(
            AT_MOST,
            "refuse",
            {"argument": "q", "upper_bound": TEN, "value": "x"},
            "value",
            id="a value",
        ),
        pytest.param(
            AT_MOST,
            "refuse",
            {"argument": "q", "upper_bound": TEN, "texts": "@a"},
            "texts",
            id="texts",
        ),
        pytest.param(
            AT_MOST,
            "refuse",
            {"argument": "q", "upper_bound": TEN, "negated": True},
            "negated",
            id="does not match",
        ),
        pytest.param(
            AT_MOST,
            "accept",
            {"argument": "q", "upper_bound": TEN},
            "effect",
            id="accept at most",
        ),
        pytest.param(
            AT_LEAST,
            "accept",
            {"argument": "q", "lower_bound": ONE},
            "effect",
            id="accept at least",
        ),
    ],
)
@pytest.mark.django_db
def test_a_rule_text_with_bounds_that_is_not_complete_or_has_a_field_with_no_effect_is_refused(
    comparison, effect, text, field
):
    with pytest.raises(ValidationError) as error:
        check_waiting_text(search_tool(), effect, comparison=comparison, **text)

    assert set(error.value.message_dict) == {field}


@pytest.mark.django_db
def test_the_effect_accept_and_equal_bounds_are_allowed_with_between():
    check_waiting_text(
        search_tool(),
        "accept",
        argument="quantity",
        comparison=BETWEEN,
        lower_bound=TEN,
        upper_bound=TEN,
    )
