"""The answer of the rules of a tool to a call that arrives."""

import re
import string
from collections.abc import Collection, Sequence
from datetime import date
from decimal import Decimal
from typing import NamedTuple

from reststroke.models import Rule, RuleText
from reststroke.statuses import CallStatus

# The reason that the gate gets when a rule refuses a call.
REFUSED_BY_RULE = "refused_by_rule"
# A rule could not compare its argument, so the call waits for a person.
RULE_EVALUATION_FAILED = "rule_evaluation_failed"
# An "accept" rule matched a tool marked "may send data out", so a person decides.
SENDS_DATA_OUT = "sends_data_out"
# An "accept" rule matched a tool whose current definition no person reviewed,
# so a person decides.
TOOL_TO_REVIEW = "tool_to_review"
# An "accept" rule matched a tool that needs the approval of several persons, and
# a rule is not a person, so persons decide. The forward also refuses a
# call that has fewer persons who accepted than its tool or a rule needs now.
SEVERAL_APPROVALS = "several_approvals"
# An "accept" rule is past its daily budget, so a person decides.
DAILY_BUDGET_USED_UP = "daily_budget_used_up"
# The requester has no right to use the tool, so a person with the
# right to decide must accept the call, even when an "accept" rule matches.
ABOVE_RIGHTS = "above_rights"
# An "accept" rule matched a call from an agent that has no right to the tool,
# so the call waits for a person.
AGENT_WITHOUT_RIGHT = "agent_without_right"
# The audit codes of a rule in observation that matched a call: the
# effect that the rule alone would have given. The call is decided as if the
# rule were not there.
OBSERVED_ACCEPT = "observed_accept"
# An "accept" rule in observation matched, but the same rule, active, would
# leave the call to a person for a fact of the tool or of the call.
OBSERVED_ACCEPT_WAITS = "observed_accept_waits"
OBSERVED_REFUSE = "observed_refuse"
OBSERVED_ASK = "observed_ask"
# A rule in observation could not compare its argument: active, it would make
# the call wait.
OBSERVED_FAILED = "observed_failed"
OBSERVATION_CODES = {
    Rule.Effect.ACCEPT: OBSERVED_ACCEPT,
    Rule.Effect.REFUSE: OBSERVED_REFUSE,
    Rule.Effect.ASK: OBSERVED_ASK,
}
# Every code of an entry that a rule in observation wrote.
ALL_OBSERVATION_CODES = (
    *OBSERVATION_CODES.values(),
    OBSERVED_ACCEPT_WAITS,
    OBSERVED_FAILED,
)


class RuleOutcome(NamedTuple):
    """The status of a new call, the rule that gave it and the audit reason code."""

    status: str
    rule: Rule | None
    reason_code: str


class RuleSource(NamedTuple):
    """A rule as a stored row cites it: its pk as text and its version, if known."""

    rule: str
    version: int | None


class Requirements(NamedTuple):
    """What a call needs from the persons who decide it.

    The level and the number of approvals are apart: each has its own source,
    because two rules can give them.

    Attributes:
        level: The sensitivity level of the call, 0 when no rule gives one.
        level_source: The "ask" rule that gave the level, ``None`` with level 0.
        approvals: The number of distinct persons who must accept the call, at
            least 1.
        approvals_source: The "ask" rule that gave the number, ``None`` when it
            is the number of the tool.
    """

    level: int
    level_source: RuleSource | None
    approvals: int
    approvals_source: RuleSource | None


class _Result:
    MATCH = "match"
    NO_MATCH = "no_match"
    FAILURE = "failure"


_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


_NUMBER_TEXT = re.compile(r"-?(0|[1-9][0-9]*)(\.[0-9]+)?")


def _number(value: object) -> Decimal | None:
    """Return the number that an argument holds, or None when it holds none.

    A number is a JSON integer or float (not a boolean), or a text of an
    optional ``-``, ASCII digits with no leading zero (``"010"`` is 10 here and
    8 for a tool that reads octal) and an optional ``.`` with ASCII digits.
    ``Decimal()`` alone also reads spaces, ``_``, ``+``, an exponent, other
    digits, ``NaN`` and ``Infinity``, so it does not decide the form. A float is
    read through its shortest text, so ``0.1`` equals the text ``"0.1"``:
    ``Decimal(0.1)`` would be its exact binary value, above ``Decimal("0.1")``.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    if isinstance(value, str) and _NUMBER_TEXT.fullmatch(value):
        return Decimal(value)
    return None


def _in_bounds(text: RuleText, number: Decimal) -> bool:
    """Return whether ``number`` is inside the bounds, both bounds included."""
    if text.comparison != RuleText.Comparison.AT_MOST and number < text.lower_bound:
        return False
    return text.comparison == RuleText.Comparison.AT_LEAST or number <= text.upper_bound


def _matches(text: RuleText, value: str) -> bool:
    if text.comparison == RuleText.Comparison.EXACT:
        return value == text.value
    ends = value.translate(_ASCII_LOWER).endswith(
        tuple(line.translate(_ASCII_LOWER) for line in text.text_lines())
    )
    return ends != text.negated


def _result(rule: Rule, arguments: dict[str, object]) -> str:
    text = rule.in_force
    if not text.argument:
        return _Result.MATCH
    if text.argument not in arguments:
        if text.gives_requirements():
            return _Result.MATCH
        return _Result.NO_MATCH
    value = arguments[text.argument]
    if text.comparison in RuleText.NUMBER_COMPARISONS:
        number = _number(value)
        if number is None:
            return _Result.FAILURE
        return _Result.MATCH if _in_bounds(text, number) else _Result.NO_MATCH
    if not isinstance(value, str):
        return _Result.FAILURE
    return _Result.MATCH if _matches(text, value) else _Result.NO_MATCH


def _in_dates(rule: Rule, today: date) -> bool:
    """Return whether ``today`` is between the dates of the rule, both included."""
    return rule.in_force.dates_state(today) is None


def rule_decides(rule: Rule, today: date) -> bool:
    """Return whether the rule in force decides on ``today``: active, within its dates."""
    return rule.in_force.mode == Rule.Mode.ACTIVE and _in_dates(rule, today)


def call_requirements(
    rules: Sequence[Rule],
    arguments: dict[str, object],
    today: date,
    *,
    tool_approvals: int,
) -> Requirements:
    """Return the requirements of a call from its tool and the rules in force on it.

    The only place that computes the sensitivity level of a call and its number
    of approvals from the rules: the arrival stores its answer, and
    ``requirements_now()`` asks it again for a stored call. The level and the
    number are each the highest among the "ask" rules that decide on ``today``
    (active, within their dates, as ``evaluate_rules()`` reads them) and that
    match the call, fail on it or miss their argument. A failed rule counts,
    because a value that a rule cannot read must not lower them; a missing
    argument counts through ``_result()``, because a missing setting must block
    the call. The source is the first rule, in pk order, of those with that
    level or that number. The number of the tool holds unless a rule asks for
    more. No database access.

    Args:
        rules: The rules of the tool, in pk order, each with its version in
            force.
        arguments: The arguments of the call.
        today: The day of the call in the default time zone.
        tool_approvals: The number of approvals of the tool.

    Returns:
        The level and the number, each with its source; level 0 and the number
        of the tool, with no source, when no rule asks for more.
    """
    found = Requirements(0, None, tool_approvals, None)
    for rule in rules:
        text = rule.in_force
        if (
            not text.gives_requirements()
            or not rule_decides(rule, today)
            or _result(rule, arguments) == _Result.NO_MATCH
        ):
            continue
        source = RuleSource(str(rule.pk), text.number)
        if text.level > found.level:
            found = found._replace(level=text.level, level_source=source)
        if text.approvals_needed > found.approvals:
            found = found._replace(
                approvals=text.approvals_needed, approvals_source=source
            )
    return found


class AcceptFacts(NamedTuple):
    """The facts of the tool and of the call that keep a matching "accept" rule from passing.

    The arrival builds them once and gives them to ``evaluate_rules()`` and to
    ``observed_rules()``, with no default, so a fact added later cannot be left
    out of one of them.

    Attributes:
        to_review: The tool is to review.
        sends_data_out: The tool is marked "may send data out".
        approvals_needed: The number of approvals of the tool.
        above_rights: The requester has no right to use the tool.
        agent_without_right: The agent has no right to the tool. False when no
            rule of the tool has the effect "accept": the arrival reads the
            right only then (``has_accept_rule()``).
    """

    to_review: bool
    sends_data_out: bool
    approvals_needed: int
    above_rights: bool
    agent_without_right: bool


def accept_waits_because(facts: AcceptFacts, *, budget_used_up: bool) -> str | None:
    """Return the code of the first fact that keeps a matching "accept" rule from passing.

    The only place that reads these facts: ``evaluate_rules()`` calls it
    for an active rule and ``observed_rules()`` for a rule in observation, so a
    fact added later changes both. The order is the one of ADR-004: the tool to
    review, the mark "may send data out", the number of approvals above 1, the
    daily budget, the rights of the requester, the right of the agent. No
    database access.

    Args:
        facts: The facts of the tool and of the call.
        budget_used_up: An "accept" rule that matches is past its daily budget.
            A rule in observation takes no budget, so it gives False.

    Returns:
        The reason code, or None when the rule would pass the call.
    """
    if facts.to_review:
        return TOOL_TO_REVIEW
    if facts.sends_data_out:
        return SENDS_DATA_OUT
    if facts.approvals_needed > 1:
        return SEVERAL_APPROVALS
    if budget_used_up:
        return DAILY_BUDGET_USED_UP
    if facts.above_rights:
        return ABOVE_RIGHTS
    if facts.agent_without_right:
        return AGENT_WITHOUT_RIGHT
    return None


def has_accept_rule(rules: Sequence[Rule]) -> bool:
    """Return whether one of the rules, active or in observation, has the effect "accept".

    Only such a rule reads ``AcceptFacts.agent_without_right``, so the arrival
    reads the right of the agent only then. No database access.
    """
    return any(rule.in_force.effect == Rule.Effect.ACCEPT for rule in rules)


def observed_rules(
    rules: Sequence[Rule],
    arguments: dict[str, object],
    today: date,
    facts: AcceptFacts,
) -> list[tuple[Rule, str]]:
    """Return the rules in observation that match or fail on the call, with the code.

    The code says what the rule alone would have given: ``observed_accept``,
    ``observed_refuse`` or ``observed_ask``, or ``observed_failed`` when the rule
    cannot compare its argument (active, it would make the call wait). A
    matching "accept" rule gives ``observed_accept_waits`` instead when a fact
    of the tool or of the call would keep it from passing the call
    (``accept_waits_because()``, without the daily budget: a rule in
    observation takes none). The code does not say what the call would have got
    with the rule active: that depends on the other rules and on the budget. A
    rule outside its dates records nothing. A rule never activated has no effect and
    records nothing. No database access.

    Args:
        rules: The rules of the tool, in pk order, each with its version in
            force.
        arguments: The arguments of the call.
        today: The day of the call in the default time zone.
        facts: The facts of the tool and of the call.

    Returns:
        The rules in observation that match or fail, in the order of ``rules``,
        with their codes.
    """
    observed = []
    for rule in rules:
        if (
            rule.in_force.mode != Rule.Mode.OBSERVATION
            or rule.in_force.effect not in OBSERVATION_CODES
            or not _in_dates(rule, today)
        ):
            continue
        result = _result(rule, arguments)
        if result == _Result.MATCH:
            code = OBSERVATION_CODES[rule.in_force.effect]
            if code == OBSERVED_ACCEPT and accept_waits_because(
                facts, budget_used_up=False
            ):
                code = OBSERVED_ACCEPT_WAITS
            observed.append((rule, code))
        elif result == _Result.FAILURE:
            observed.append((rule, OBSERVED_FAILED))
    return observed


def _results(
    rules: Sequence[Rule], arguments: dict[str, object], today: date
) -> list[tuple[Rule, str]]:
    """Return the result of each rule that decides on ``today`` for the arguments."""
    return [
        (rule, _result(rule, arguments)) for rule in rules if rule_decides(rule, today)
    ]


def _first(
    results: Sequence[tuple[Rule, str]], effect: str | None, result: str
) -> Rule | None:
    """Return the first rule with ``effect`` (any if None) that gave ``result``."""
    for rule, outcome in results:
        if outcome == result and effect in (None, rule.in_force.effect):
            return rule
    return None


def _outcome_over_accept(results: Sequence[tuple[Rule, str]]) -> RuleOutcome | None:
    """Return the outcome of a rule that wins over "accept", or None.

    The one place of the order of the effects above "accept": a matching
    "refuse", then a failed rule of any effect, then a matching "ask".
    """
    refuse = _first(results, Rule.Effect.REFUSE, _Result.MATCH)
    if refuse is not None:
        return RuleOutcome(CallStatus.REFUSED, refuse, "")
    failed = _first(results, None, _Result.FAILURE)
    if failed is not None:
        return RuleOutcome(CallStatus.PENDING, failed, RULE_EVALUATION_FAILED)
    ask = _first(results, Rule.Effect.ASK, _Result.MATCH)
    if ask is not None:
        return RuleOutcome(CallStatus.PENDING, ask, "")
    return None


def accept_is_overridden(
    rules: Sequence[Rule], arguments: dict[str, object], today: date
) -> bool:
    """Return whether a rule that wins over "accept" decides the call.

    A "refuse" rule that matches, a rule that fails on the arguments and an
    "ask" rule that matches each win over every "accept" rule
    (``evaluate_rules()``), so an "accept" rule that a person would write for
    the call would not pass the next call like it. A rule in observation and a
    rule outside its dates decide nothing and do not count. No database access.

    Args:
        rules: The rules of the tool, each with its version in force.
        arguments: The arguments of the call.
        today: The day of the call in the default time zone.
    """
    return _outcome_over_accept(_results(rules, arguments, today)) is not None


def evaluate_rules(
    rules: Sequence[Rule],
    arguments: dict[str, object],
    used_up: Collection[int],
    today: date,
    facts: AcceptFacts,
) -> RuleOutcome:
    """Return the outcome of the rules of a tool for the arguments of a call.

    ``rules`` are in pk order, each with its version in force (``in_force``),
    which gives the text that decides. A rule has no effect outside its dates: on a day
    before its start date or after its end date, both included, it is as if it
    were not in ``rules`` (it cannot match, fail or be cited). ``today`` is the
    day of the call in the default time zone. A rule in observation is
    left out in the same way. The strictest outcome
    wins: a matching "refuse", then a failed rule of any effect (the call
    waits, so "accept" never passes on a failure), then a matching "ask", then
    a matching "accept"; else the call waits and no rule is cited. A matching
    "accept" on a tool marked ``sends_data_out`` gives a call that waits, cites
    the rule and carries the reason code ``sends_data_out``: no rule accepts a
    call to a marked tool. A matching "accept" on a tool to review does the
    same with the code ``tool_to_review``, which comes first: the change of the
    tool is what the person must read. A matching "accept" on a tool with
    ``approvals_needed`` above 1 does the same with the code
    ``several_approvals``, after the two codes above and before the daily
    budget: a rule is not a person, and a budget code would clear the next day
    for a call that no rule may accept. It is the number of the tool: a
    rule that asks for several approvals is an "ask" rule, which wins over an
    "accept" rule by itself. A matching "accept" also waits, after the budget,
    with the code ``above_rights`` or ``agent_without_right`` from ``facts``,
    citing the first matching "accept" rule. The cited rule is
    the first of its effect in ``rules``. An "ask" rule with a level above 0 or a number of approvals above
    1 matches a call that lacks its argument (``_result()``), so the call waits
    and no "accept" rule passes it. No database access.
    """
    results = _results(rules, arguments, today)
    over_accept = _outcome_over_accept(results)
    if over_accept is not None:
        return over_accept
    accept = _first(results, Rule.Effect.ACCEPT, _Result.MATCH)
    if accept is not None:
        used_up_rule = next(
            (
                rule
                for rule, outcome in results
                if outcome == _Result.MATCH
                and rule.in_force.effect == Rule.Effect.ACCEPT
                and rule.pk in used_up
            ),
            None,
        )
        waits = accept_waits_because(facts, budget_used_up=used_up_rule is not None)
        if waits == DAILY_BUDGET_USED_UP:
            return RuleOutcome(CallStatus.PENDING, used_up_rule, waits)
        if waits is not None:
            return RuleOutcome(CallStatus.PENDING, accept, waits)
        return RuleOutcome(CallStatus.ACCEPTED, accept, "")
    return RuleOutcome(CallStatus.PENDING, None, "")
