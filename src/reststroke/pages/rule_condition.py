"""The words of the condition of a rule: which calls it covers.

``condition_parts()`` is the one place of these words. The page of a call, the
page of a rule on trial and the page that activates a rule all call it, so a
comparison has the same words everywhere.
"""

from decimal import Decimal

from django.utils.translation import gettext, pgettext

from reststroke.models import RuleText
from reststroke.pages.text_parts import Part, parts_of
from reststroke.utils.characters import show_hidden

COMPARISON = RuleText.Comparison


def condition_parts(text: RuleText) -> list[Part]:
    """Return the condition of a rule text as words and values.

    It is the name of the argument, then the words of the comparison. A rule
    with no argument covers every call to the tool. Each value, and the name,
    is a part marked apart from the words, with its hidden characters shown as
    escapes. An empty value is ``""``. A bound shows with no useless zero.

    Args:
        text: A rule text: a version in force, or a waiting text.

    Returns:
        The parts, with no final full stop except for a rule on every call.
    """
    if not text.argument:
        return [Part(gettext("Every call to this tool."))]
    return [Part(show_hidden(text.argument), True), Part(" "), *_words(text)]


def _value(text: str) -> str:
    return show_hidden(text) or '""'


def _bound(number: Decimal | None) -> str:
    return format(number.normalize(), "f") if number is not None else '""'


def _words(text: RuleText) -> list[Part]:
    comparison = text.comparison
    if comparison == COMPARISON.EXACT:
        return parts_of(gettext("is exactly %(a)s"), {"a": _value(text.value)})
    if comparison == COMPARISON.AT_MOST:
        return parts_of(gettext("is at most %(a)s"), {"a": _bound(text.upper_bound)})
    if comparison == COMPARISON.AT_LEAST:
        return parts_of(gettext("is at least %(a)s"), {"a": _bound(text.lower_bound)})
    if comparison == COMPARISON.BETWEEN:
        return parts_of(
            gettext("is between %(a)s and %(b)s"),
            {"a": _bound(text.lower_bound), "b": _bound(text.upper_bound)},
        )
    return _ends_with(text)


def _ends_with(text: RuleText) -> list[Part]:
    items = [_value(line) for line in text.text_lines()]
    *first, last = items
    if not text.negated:
        sentences = (
            gettext("ends with %(a)s"),
            gettext("ends with %(a)s or %(b)s"),
            gettext("ends with %(head)s or %(last)s"),
        )
        separator = ", "
    else:
        sentences = (
            gettext("does not end with %(a)s"),
            gettext("ends with neither %(a)s nor %(b)s"),
            gettext("ends with neither %(head)s nor %(last)s"),
        )
        separator = pgettext(
            "separator in a list of what a text does not end with", ", "
        )
    if len(items) == 1:
        return parts_of(sentences[0], {"a": last})
    if len(items) == 2:
        return parts_of(sentences[1], {"a": first[0], "b": last})
    head: list[Part] = []
    for item in first:
        if head:
            head.append(Part(separator))
        head.append(Part(item, True))
    return parts_of(sentences[2], {"head": head, "last": last})
