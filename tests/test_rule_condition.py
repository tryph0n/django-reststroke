"""The words of the condition of a rule, in English and in French."""

from decimal import Decimal

import pytest
from django.utils import translation
from rules import rule_text

from reststroke.models import Rule, RuleVersion
from reststroke.pages.rule_condition import condition_parts

COMPARISON = Rule.Comparison
ZWSP = chr(0x200B)


def condition(language, **text):
    fields = rule_text(Rule.Effect.REFUSE, **text)
    with translation.override(language):
        return condition_parts(RuleVersion(rule="1", number=1, **fields))


def words(parts):
    return "".join(part.text for part in parts)


def values(parts):
    return [part.text for part in parts if part.is_value]


@pytest.mark.parametrize(
    ("text", "english", "french", "marked"),
    [
        ({}, "Every call to this tool.", "Tout appel à cet outil.", []),
        (
            {"argument": "to", "value": "bob"},
            "to is exactly bob",
            "to est exactement bob",
            ["to", "bob"],
        ),
        (
            {"argument": "to", "value": ""},
            'to is exactly ""',
            'to est exactement ""',
            ["to", '""'],
        ),
        (
            {"argument": "to", "comparison": COMPARISON.ENDS_WITH, "texts": "a or b"},
            "to ends with a or b",
            "to finit par a or b",
            ["to", "a or b"],
        ),
        (
            {"argument": "to", "comparison": COMPARISON.ENDS_WITH, "texts": "a\nb"},
            "to ends with a or b",
            "to finit par a ou b",
            ["to", "a", "b"],
        ),
        (
            {
                "argument": "to",
                "comparison": COMPARISON.ENDS_WITH,
                "texts": "a\nb\nc\nd",
            },
            "to ends with a, b, c or d",
            "to finit par a, b, c ou d",
            ["to", "a", "b", "c", "d"],
        ),
        (
            {
                "argument": "to",
                "comparison": COMPARISON.ENDS_WITH,
                "negated": True,
                "texts": "a",
            },
            "to does not end with a",
            "to ne finit pas par a",
            ["to", "a"],
        ),
        (
            {
                "argument": "to",
                "comparison": COMPARISON.ENDS_WITH,
                "negated": True,
                "texts": "a\nb",
            },
            "to ends with neither a nor b",
            "to ne finit ni par a ni par b",
            ["to", "a", "b"],
        ),
        (
            {
                "argument": "to",
                "comparison": COMPARISON.ENDS_WITH,
                "negated": True,
                "texts": "a\nb\nc",
            },
            "to ends with neither a, b nor c",
            "to ne finit ni par a, ni par b, ni par c",
            ["to", "a", "b", "c"],
        ),
        (
            {
                "argument": "n",
                "comparison": COMPARISON.AT_MOST,
                "upper_bound": Decimal("100.0000000000"),
            },
            "n is at most 100",
            "n est au plus 100",
            ["n", "100"],
        ),
        (
            {
                "argument": "n",
                "comparison": COMPARISON.AT_LEAST,
                "lower_bound": Decimal("0.5000000000"),
            },
            "n is at least 0.5",
            "n est au moins 0.5",
            ["n", "0.5"],
        ),
        (
            {
                "argument": "n",
                "comparison": COMPARISON.BETWEEN,
                "lower_bound": Decimal(1),
                "upper_bound": Decimal(20),
            },
            "n is between 1 and 20",
            "n est entre 1 et 20",
            ["n", "1", "20"],
        ),
        (
            {"argument": "to", "value": "a" + ZWSP},
            "to is exactly a\\u200b",
            "to est exactement a\\u200b",
            ["to", "a\\u200b"],
        ),
    ],
    ids=[
        "every-call",
        "exact",
        "exact-empty",
        "one-text-with-or-inside",
        "two-texts",
        "four-texts",
        "negated-one",
        "negated-two",
        "negated-three",
        "at-most",
        "at-least",
        "between",
        "hidden-character",
    ],
)
def test_each_comparison_gives_its_words_in_both_languages_with_each_value_apart(
    text, english, french, marked
):
    assert words(condition("en", **text)) == english
    assert words(condition("fr", **text)) == french
    assert values(condition("en", **text)) == marked
