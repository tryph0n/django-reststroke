"""What reststroke noticed about a call: the facts of the block "Noted by reststroke".

A fact says what reststroke read, never that a call is safe, and the block shows
a fact only when it is true. ``FACT_SOURCES`` is the one list of the places that
give facts: a new kind of fact is a function added to it, and the block and its
template stay as they are.
"""

from collections.abc import Callable, Iterable
from typing import NamedTuple

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext

from reststroke.models import AuditEntry, Call, RuleVersion
from reststroke.pages.argument_text import (
    argument_text,
    main_argument_of,
    names_in_order,
)
from reststroke.pages.rule_condition import condition_parts
from reststroke.pages.text_parts import Part, parts_of
from reststroke.rules.evaluation import OBSERVED_REFUSE
from reststroke.utils.characters import is_hidden, show_hidden

# A line of more than this many characters is quoted around the hidden character.
WHOLE_LINE_CHARACTERS = 160
CHARACTERS_AROUND = 70
CUT = "…"


class Fact(NamedTuple):
    """One line of the block, and the text that it quotes, if any.

    Attributes:
        parts: The sentence, its values apart from the words.
        quote: A text from the call that the line points at, with its hidden
            characters shown as escapes, or "".
    """

    parts: list[Part]
    quote: str = ""


def facts_of(call: Call, reader: AbstractUser) -> list[Fact]:
    """Return the facts of a call that are true, in the order of ``FACT_SOURCES``.

    Args:
        call: The call, with its ``tool`` readable.
        reader: The person who reads the page.

    Returns:
        The facts. An empty list gives no block.
    """
    if call.content_emptied_at is not None:
        return []
    return [fact for source in FACT_SOURCES for fact in source(call, reader)]


def _trial_facts(call: Call, reader: AbstractUser) -> list[Fact]:
    """Give a fact for each rule on trial that would have refused the call.

    The audit entries of the call are read through ``call.audit_entries``, so a
    page that prefetched them adds no query. The entry says which rule and which
    version. The condition is read in
    the stored version: the rule can change or go after the arrival. A version
    that is no longer stored leaves the sentence alone. A rule that would have
    accepted, asked a person or failed to compare gives nothing here, because
    "a rule would have accepted" would read as a green light.
    """
    entries = [
        entry
        for entry in call.audit_entries.all()
        if entry.reason_code == OBSERVED_REFUSE
    ]
    versions = _cited_versions(entries)
    sentence = Part(gettext("A rule on trial would have refused this call."))
    facts = []
    for entry in entries:
        version = versions.get((entry.rule, entry.rule_version))
        if version is None:
            facts.append(Fact([sentence]))
            continue
        condition = condition_parts(version)
        stop = condition[-1].is_value or not condition[-1].text.endswith(".")
        facts.append(
            Fact([*condition, *([Part(".")] if stop else []), Part(" "), sentence])
        )
    return facts


def _cited_versions(
    entries: Iterable[AuditEntry],
) -> dict[tuple[str, int | None], RuleVersion]:
    """Return the version that each entry cites, in one query, when it is stored."""
    cited = {
        (entry.rule, entry.rule_version)
        for entry in entries
        if entry.rule_version is not None
    }
    if not cited:
        return {}
    return {
        (row.rule, row.number): row
        for row in RuleVersion.objects.filter(
            rule__in={rule for rule, _ in cited},
            number__in={number for _, number in cited},
        )
        if (row.rule, row.number) in cited
    }


def _quoted_name_facts(call: Call, reader: AbstractUser) -> list[Fact]:
    """Give a fact when the text that the agent quotes holds the name of the tool.

    The name is searched as the agent sees it: the server and the tool joined
    with ``/`` and with ``_``. The exact name only: a text that describes the
    tool in other words gives nothing. The text comes from outside, so the name
    is shown apart, as a value.
    """
    found = [
        (call.evidence.index(name), name)
        for name in (
            f"{call.server_name}{joiner}{call.tool_name}" for joiner in ("/", "_")
        )
        if name in call.evidence
    ]
    if not found:
        return []
    name = min(found)[1]
    return [
        Fact(
            [
                Part(
                    gettext(
                        "The text that the agent quotes contains the name of this tool:"
                    )
                    + " "
                ),
                Part(show_hidden(name), True),
                Part("."),
            ]
        )
    ]


def _hidden_character_facts(call: Call, reader: AbstractUser) -> list[Fact]:
    """Give a fact for each argument whose value holds a hidden character.

    The fact names the first line that holds one and quotes it.
    """
    facts = []
    for name in names_in_order(call.arguments, main_argument_of(call)):
        lines = argument_text(call.arguments[name]).split("\n")
        number = next(
            (n for n, line in enumerate(lines, 1) if any(map(is_hidden, line))), None
        )
        if number is None:
            continue
        facts.append(
            Fact(
                parts_of(
                    gettext("%(arg)s, line %(n)s: a hidden character."),
                    {"arg": show_hidden(name), "n": str(number)},
                ),
                _around(lines[number - 1]),
            )
        )
    return facts


def _around(line: str) -> str:
    """Return the line shown, or its part around the first hidden character.

    A line of more than ``WHOLE_LINE_CHARACTERS`` is cut to the characters
    before and after the first hidden one, with "…" at each cut: the person must
    see the place, not the whole line again.
    """
    if len(line) <= WHOLE_LINE_CHARACTERS:
        return show_hidden(line)
    at = next(n for n, character in enumerate(line) if is_hidden(character))
    start, end = max(at - CHARACTERS_AROUND, 0), at + 1 + CHARACTERS_AROUND
    return (
        (f"{CUT} " if start > 0 else "")
        + show_hidden(line[start:end])
        + (f" {CUT}" if end < len(line) else "")
    )


FACT_SOURCES: tuple[Callable[[Call, AbstractUser], list[Fact]], ...] = (
    _trial_facts,
    _quoted_name_facts,
    _hidden_character_facts,
)
