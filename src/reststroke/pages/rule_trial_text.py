"""The sentences of a rule on trial: the rule, its numbers and its table.

``calls.rule_trials`` gives facts and no text. Each sentence of the numbers shows
in its case only, and no sentence says 0 for a number that is not known: a count
that the reader may not have, or a total whose end of trial is not known, has its
own sentence.

A count sentence agrees in number with ``n`` in French and with ``total`` in
English, and gettext picks the plural with one number. So each sentence with both
has a text for ``total`` of 1 (where both agree: ``n`` is 0 or 1) and a plural on
``n`` for the others, which English writes with the same text in both forms.
"""

from django.utils.formats import number_format
from django.utils.translation import gettext, ngettext, pgettext

from reststroke.calls.rule_trials import TrialCounts, TrialNumbers
from reststroke.models import Rule, RuleText
from reststroke.pages.rule_condition import condition_parts
from reststroke.pages.text_parts import Part, parts_of
from reststroke.rules.evaluation import (
    OBSERVED_ACCEPT,
    OBSERVED_ACCEPT_WAITS,
    OBSERVED_FAILED,
    OBSERVED_REFUSE,
)
from reststroke.utils.characters import show_hidden


def grouped(number: int) -> str:
    """Return a number with the thousands set apart, as the locale writes it."""
    return number_format(number, force_grouping=True)


def rule_sentence(
    tool_name: str, version: RuleText, personal: bool | None
) -> list[Part]:
    """Return the rule as a sentence, with its condition in the words of a rule.

    A rule with no argument covers every call, which is false for a personal rule:
    this one says that it covers the calls of one person, and does not name them.
    When nothing says whether the rule is personal (it was deleted, and no record
    of that is left), the sentence gives no scope.

    Args:
        tool_name: The tool as shown, hidden characters escaped.
        version: The version of the rule.
        personal: Whether the rule covers one person only, None when not known.
    """
    values = {"tool": tool_name}
    if version.effect == Rule.Effect.ACCEPT:
        rule = parts_of(gettext("Accept %(tool)s"), values)
    elif version.effect == Rule.Effect.REFUSE:
        rule = parts_of(gettext("Refuse %(tool)s"), values)
    elif version.approvals_needed == 1:
        rule = parts_of(gettext("Ask a person before %(tool)s"), values)
    else:
        rule = parts_of(
            gettext("Ask %(needed)s persons before %(tool)s"),
            {**values, "needed": str(version.approvals_needed)},
        )
    if version.argument:
        rule = parts_of(
            gettext("%(rule)s when %(condition)s"),
            {"rule": rule, "condition": condition_parts(version)},
        )
    if personal:
        return [*rule, Part(gettext(", only for the calls of one person"))]
    if personal is False and not version.argument:
        return [*rule, Part(gettext(", for all calls"))]
    return rule


def _subject(pronoun: bool, start: bool) -> str:
    """Return who a sentence speaks of: "it" on the page of the rule, else the rule."""
    if pronoun:
        return (
            pgettext("rule on trial, at the start of a sentence", "It")
            if start
            else pgettext("rule on trial, in a sentence", "it")
        )
    return (
        pgettext("rule on trial, at the start of a sentence", "A rule on trial")
        if start
        else pgettext("rule on trial, in a sentence", "a rule on trial")
    )


def _refuse(n: int, total: int | None) -> str:
    if total is None:
        return ngettext(
            "%(subject)s would have refused %(n)s call.",
            "%(subject)s would have refused %(n)s calls.",
            n,
        )
    if total == 1:
        return gettext("%(subject)s would have refused %(n)s of %(total)s call.")
    return ngettext(
        "%(subject)s would have refused %(n)s of %(total)s calls.",
        "%(subject)s would have refused %(n)s of %(total)s calls.",
        n,
    )


def _accept(n: int, total: int | None) -> str:
    if total is None:
        return ngettext(
            "On its own, %(subject)s would have accepted %(n)s call.",
            "On its own, %(subject)s would have accepted %(n)s calls.",
            n,
        )
    if total == 1:
        return gettext(
            "On its own, %(subject)s would have accepted %(n)s of %(total)s call."
        )
    return ngettext(
        "On its own, %(subject)s would have accepted %(n)s of %(total)s calls.",
        "On its own, %(subject)s would have accepted %(n)s of %(total)s calls.",
        n,
    )


def _ask_one(n: int, total: int | None) -> str:
    if total is None:
        return ngettext(
            "On its own, %(subject)s would have asked for a person on %(n)s call.",
            "On its own, %(subject)s would have asked for a person on %(n)s calls.",
            n,
        )
    if total == 1:
        return gettext(
            "On its own, %(subject)s would have asked for a person on "
            "%(n)s of %(total)s call."
        )
    return ngettext(
        "On its own, %(subject)s would have asked for a person on "
        "%(n)s of %(total)s calls.",
        "On its own, %(subject)s would have asked for a person on "
        "%(n)s of %(total)s calls.",
        n,
    )


def _ask_several(n: int, total: int | None) -> str:
    if total is None:
        return ngettext(
            "On its own, %(subject)s would have asked for %(needed)s persons "
            "on %(n)s call.",
            "On its own, %(subject)s would have asked for %(needed)s persons "
            "on %(n)s calls.",
            n,
        )
    if total == 1:
        return gettext(
            "On its own, %(subject)s would have asked for %(needed)s persons "
            "on %(n)s of %(total)s call."
        )
    return ngettext(
        "On its own, %(subject)s would have asked for %(needed)s persons "
        "on %(n)s of %(total)s calls.",
        "On its own, %(subject)s would have asked for %(needed)s persons "
        "on %(n)s of %(total)s calls.",
        n,
    )


def opening_sentence(
    version: RuleText, counts: TrialNumbers, *, pronoun: bool = True
) -> str:
    """Return the first sentence of the numbers: what the rule alone would have done.

    Args:
        version: The version of the rule.
        counts: Its numbers, at least the total and the calls that it matched.
        pronoun: True for "It" on the page of the rule, False for "A rule on
            trial" where the sentence stands alone, on the page of the tool.
    """
    if counts.total == 0:
        return gettext("%(subject)s has matched no call yet.") % {
            "subject": _subject(pronoun, True)
        }
    effect = version.effect
    if effect == Rule.Effect.REFUSE:
        text, start = _refuse(counts.matched, counts.total), True
    elif effect == Rule.Effect.ACCEPT:
        text, start = _accept(counts.matched, counts.total), False
    elif version.approvals_needed == 1:
        text, start = _ask_one(counts.matched, counts.total), False
    else:
        text, start = _ask_several(counts.matched, counts.total), False
    return text % {
        "subject": _subject(pronoun, start),
        "n": grouped(counts.matched),
        "total": grouped(counts.total) if counts.total is not None else "",
        "needed": version.approvals_needed,
    }


def _decided_sentence(version: RuleText, counts: TrialCounts) -> str | None:
    """Return what the persons did of the calls that they decided, None when none."""
    if not counts.decided or version.effect == Rule.Effect.ASK:
        return None
    values = {"decided": grouped(counts.decided), "n": grouped(counts.opposite)}
    if version.effect == Rule.Effect.REFUSE:
        return (
            ngettext(
                "A person accepted %(n)s of the %(decided)s that a person already decided.",
                "A person accepted %(n)s of the %(decided)s that a person already decided.",
                counts.decided,
            )
            % values
        )
    return (
        ngettext(
            "A person refused %(n)s of the %(decided)s that a person already decided.",
            "A person refused %(n)s of the %(decided)s that a person already decided.",
            counts.decided,
        )
        % values
    )


def count_sentences(
    version: RuleText, counts: TrialCounts, *, pronoun: bool = True
) -> list[list[Part]]:
    """Return the sentences of the numbers of a rule, each in its case only.

    Args:
        version: The version of the rule.
        counts: Its numbers, for a reader who has them.
        pronoun: See ``opening_sentence()``.
    """
    sentences: list[list[Part]] = [
        [Part(opening_sentence(version, counts, pronoun=pronoun))]
    ]
    if counts.total == 0:
        return sentences
    decided = _decided_sentence(version, counts)
    if decided:
        sentences.append([Part(decided)])
    accepts = version.effect == Rule.Effect.ACCEPT
    if accepts and version.daily_budget is not None:
        sentences.append([Part(gettext("Its daily budget is not counted."))])
    if accepts and counts.waits:
        sentences.append(
            [
                Part(
                    ngettext(
                        "For %(n)s other, on its own, it would have left the decision "
                        "to a person, because of the tool, the requester or the agent.",
                        "For %(n)s others, on its own, it would have left the decision "
                        "to a person, because of the tool, the requester or the agent.",
                        counts.waits,
                    )
                    % {"n": grouped(counts.waits)}
                )
            ]
        )
        if counts.waits_opposite:
            sentences.append(
                [
                    Part(
                        gettext("A person refused %(refused)s of them.")
                        % {"refused": grouped(counts.waits_opposite)}
                    )
                ]
            )
    if counts.failed:
        # The count first, so that only the name of the argument stays a placeholder.
        text = ngettext(
            "On %(n)s call, it could not compare %(arg)s: on its own, it would "
            "have left it to a person.",
            "On %(n)s calls, it could not compare %(arg)s: on its own, it would "
            "have left them to a person.",
            counts.failed,
        ) % {"n": grouped(counts.failed), "arg": "%(arg)s"}
        sentences.append(parts_of(text, {"arg": show_hidden(version.argument)}))
    return sentences


def no_numbers_sentence() -> str:
    """Return the sentence for a reader who may not have the numbers."""
    return gettext(
        "The numbers are not given: reststroke cannot check fast enough which "
        "calls you may open."
    )


def no_numbers_line() -> str:
    """Return the line of a rule on the page of a tool, for a reader with no numbers.

    The line stands alone, so it says that the rule is on trial.
    """
    return gettext(
        "A rule on trial: its numbers are not given, because reststroke cannot "
        "check fast enough which calls you may open."
    )


def no_total_sentence() -> str:
    """Return the sentence for a trial whose end is not known."""
    return gettext(
        "The number of calls to the tool during this trial is not known: the "
        "record of its end is gone."
    )


def alone_text(code: str, version: RuleText) -> str:
    """Return what the rule alone would have done with a call, for the table.

    Args:
        code: The observation code of the rule on the call.
        version: The version of the rule.
    """
    if code == OBSERVED_REFUSE:
        return pgettext("what a rule on trial alone would have done", "Refused")
    if code == OBSERVED_ACCEPT:
        return pgettext("what a rule on trial alone would have done", "Accepted")
    if code == OBSERVED_ACCEPT_WAITS:
        return gettext("Accepted, but a person would still have decided")
    if code == OBSERVED_FAILED:
        return gettext("Cannot compare: a person decides")
    needed, level = version.approvals_needed, version.level
    if needed == 1:
        if level:
            return gettext("A person decides, level %(level)s") % {"level": level}
        return gettext("A person decides")
    if level:
        return gettext("%(needed)s persons decide, level %(level)s") % {
            "needed": needed,
            "level": level,
        }
    return gettext("%(needed)s persons decide") % {"needed": needed}


def opposite_text(code: str) -> str:
    """Return what happened when a person decided the opposite of the rule."""
    if code == OBSERVED_REFUSE:
        return gettext("Accepted by a person, the opposite of the rule")
    return gettext("Refused by a person, the opposite of the rule")
