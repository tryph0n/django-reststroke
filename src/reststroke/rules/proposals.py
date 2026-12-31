"""The proposals of rules that come from the repeated decisions of persons."""

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from reststroke.models import Call, Decision, Rule, RuleText, Tool, WaitingRuleText
from reststroke.models.rules import is_plain_text
from reststroke.models.tools import ToolReview
from reststroke.rules.in_force import requirements_now, rules_in_force
from reststroke.tools.reviews import LAST_REVIEW_ORDER

# A group gives a proposal from this number of calls: the need is decisions that
# repeat, and the page shows the number so that the person judges its weight.
MINIMUM_CALLS = 2

_EFFECT_OF_OUTCOME = {
    Decision.Outcome.ACCEPTED: Rule.Effect.ACCEPT,
    Decision.Outcome.REFUSED: Rule.Effect.REFUSE,
}
_LENGTH = {
    field: RuleText._meta.get_field(field).max_length for field in ("argument", "value")
}
_MISSING = object()


@dataclass(frozen=True)
class ProposalCall:
    """A call of a proposal, with the time of its last decision by a person."""

    call_id: int
    decided_at: datetime


@dataclass(frozen=True)
class Proposal:
    """A rule that persons could write, with the calls that it comes from.

    Attributes:
        effect: ``Rule.Effect.ACCEPT`` or ``Rule.Effect.REFUSE``.
        argument: The argument name, empty for every call to the tool.
        value: The exact text of the argument, empty for every call.
        calls: The calls whose decisions give the proposal, newest decision first.
        varied: For an "accept" proposal on one argument, the names of the other
            arguments whose value differs among the calls or is missing from
            some, sorted; empty otherwise.
        has_others: For an "accept" proposal on one argument, whether the calls
            hold any other argument. It tells "none differed" (``varied`` empty
            and ``has_others`` true) from "no other argument" (``has_others``
            false). False for every other proposal.
    """

    effect: str
    argument: str
    value: str
    calls: tuple[ProposalCall, ...]
    varied: tuple[str, ...]
    has_others: bool = False


@dataclass(frozen=True)
class _Counted:
    """A call with the effects of its decisions and its last one.

    ``counts`` is False for a call that the counting leaves out but that a
    person decided: it counts in no proposal and only blocks the proposal of
    the other effect in each group that it falls in.
    ``several`` is True for a call that needs more than one approval.
    ``level`` is the sensitivity level of the call now (``requirements_now()``).
    """

    call: Call
    effects: frozenset[str]
    decided_at: datetime
    level: int
    counts: bool = True
    several: bool = False


@dataclass(frozen=True)
class ProposalsRead:
    """The proposals of a tool and the highest level of the calls read for them.

    Attributes:
        proposals: The proposals, most calls first.
        level: The highest sensitivity level now among the calls with a decision
            by a person, left-out calls included; 0 for a tool to review, which
            reads no call. A proposal groups the calls, and a missing proposal
            tells that some call differs, so a reader whose right is below this
            level must not read the proposals (see ``covers_proposals()``).
    """

    proposals: list[Proposal]
    level: int


def read_proposals(tool: Tool) -> ProposalsRead:
    """Return the proposals of ``tool`` with the highest level of the calls read.

    The proposal with most calls comes first.

    The proposals are computed now from the stored calls and decisions, and
    written nowhere: nothing that decides a call reads them. Only the decisions
    of persons count, except a decision on the call that the person made. A
    call does not count when its level is above 0, when it holds an acceptance
    by a person of values that it no longer has, or when it arrived before the
    last review of the tool (a level is read at its arrival and now, with
    ``requirements_now()``). A tool to review gives none.

    A call that needs more than one approval, at its arrival or now, counts for
    a "refuse" proposal and not for an "accept" one: the refusal of one person
    refuses it, and a "refuse" rule wins over every other rule and passes no
    call, whereas no "accept" rule passes such a call. So a tool that needs
    several approvals keeps its "refuse" proposals only. A call that does not
    count but that a person decided still blocks the proposal of the other
    effect in each group that it falls in, and is shown in no proposal: its
    values may be hidden, and a rule would go against a person. So does a
    decision of the requester on a call that counts: it adds its effect to the
    call and never makes a call count.

    A group of counted calls, every call or those whose argument ``N`` is
    exactly the text ``V``, gives a proposal when it holds at least
    ``MINIMUM_CALLS`` calls and all their decisions have one outcome. No
    proposal comes from an argument whose name or value is not a plain text of
    1 to 255 characters, nor an "accept" proposal for a tool that sends data out,
    nor a proposal that a rule of the tool for
    every requester already holds, waiting or in force, with the same effect,
    argument and text.

    Args:
        tool: The tool, as stored; the caller locks its row when it needs the
            answer to hold until its commit.

    Returns:
        The proposals, ordered by their number of calls (largest first), then
        "every call" first, then by argument and value, and the highest level.
    """
    if tool.to_review:
        return ProposalsRead([], 0)
    rules = rules_in_force([tool.pk])[tool.pk]
    counted = _counted_calls(tool, rules)
    level = max((item.level for item in counted), default=0)
    groups: dict[tuple[str, str], list[_Counted]] = defaultdict(list)
    for item in counted:
        groups[("", "")].append(item)
        arguments = item.call.arguments
        if not isinstance(arguments, dict):
            continue
        for name, value in arguments.items():
            if (
                _is_rule_text(name, "argument")
                and isinstance(value, str)
                and _is_rule_text(value, "value")
            ):
                groups[(name, value)].append(item)
    held = _held_by_rules(tool, rules)
    accept_allowed = not tool.sends_data_out
    proposals = []
    for (name, value), items in groups.items():
        effects = set().union(*(item.effects for item in items))
        if len(effects) != 1:
            continue
        (effect,) = effects
        if effect == Rule.Effect.ACCEPT and not accept_allowed:
            continue
        items = [
            item
            for item in items
            if item.counts and not (effect == Rule.Effect.ACCEPT and item.several)
        ]
        if len(items) < MINIMUM_CALLS or (effect, name, value) in held:
            continue
        proposals.append(_proposal(effect, name, value, items))
    proposals.sort(key=lambda p: (-len(p.calls), p.argument, p.value, p.effect))
    return ProposalsRead(proposals, level)


def _is_rule_text(text: str, field: str) -> bool:
    return 0 < len(text) <= _LENGTH[field] and is_plain_text(text)


def _counted_calls(tool: Tool, rules: list[Rule]) -> list[_Counted]:
    """Return the calls that count or block, with their decisions of persons."""
    review = ToolReview.objects.filter(tool=tool).order_by(*LAST_REVIEW_ORDER).first()
    decisions = (
        Decision.objects.filter(call__tool=tool, decided_by__isnull=False)
        .select_related("call")
        .order_by("call_id", "decided_at", "pk")
    )
    cutoff = None if review is None else review.created_at
    by_call: dict[int, list[Decision]] = defaultdict(list)
    for decision in decisions:
        by_call[decision.call_id].append(decision)
    counted = []
    for decided in by_call.values():
        call = decided[0].call
        call.tool = tool
        counted.append(_count(call, decided, rules, cutoff))
    return counted


def _count(
    call: Call, decided: list[Decision], rules: list[Rule], cutoff: datetime | None
) -> _Counted:
    """Return the call as it counts, or as it blocks when it is left out."""
    others = [d for d in decided if d.decided_by_id != call.requester_id]
    fingerprint = call.compute_fingerprint()
    now = requirements_now(call, rules)
    left_out = (
        now.level > 0
        or (cutoff is not None and call.created_at < cutoff)
        or not others
        or any(
            d.outcome == Decision.Outcome.ACCEPTED and d.fingerprint != fingerprint
            for d in decided
        )
    )
    several = now.approvals > 1
    effects = frozenset(_EFFECT_OF_OUTCOME[d.outcome] for d in decided)
    if left_out:
        return _Counted(
            call,
            effects,
            max(d.decided_at for d in decided),
            level=now.level,
            counts=False,
        )
    return _Counted(
        call,
        effects,
        max(d.decided_at for d in others),
        level=now.level,
        several=several,
    )


def _held_by_rules(tool: Tool, rules: list[Rule]) -> set[tuple[str, str, str]]:
    """Return the (effect, argument, value) of each text that a rule for all holds."""
    texts: list[RuleText] = [rule.in_force for rule in rules]
    texts += WaitingRuleText.objects.filter(rule__tool=tool, rule__person__isnull=True)
    return {(text.effect, text.argument, text.value) for text in texts}


def _proposal(effect: str, name: str, value: str, items: list[_Counted]) -> Proposal:
    ordered = sorted(items, key=lambda i: (i.decided_at, i.call.pk), reverse=True)
    varied: tuple[str, ...] = ()
    has_others = False
    if effect == Rule.Effect.ACCEPT and name:
        varied, has_others = _varied_arguments(name, [item.call for item in items])
    return Proposal(
        effect,
        name,
        value,
        tuple(ProposalCall(i.call.pk, i.decided_at) for i in ordered),
        varied,
        has_others,
    )


def _varied_arguments(name: str, calls: list[Call]) -> tuple[tuple[str, ...], bool]:
    """Return the other argument names whose value differs or is missing in some call.

    The second item tells whether the calls hold any other argument.
    """
    values: dict[str, set[Any]] = defaultdict(set)
    names = {key for call in calls for key in call.arguments if key != name}
    for call in calls:
        for key in names:
            found = call.arguments.get(key, _MISSING)
            values[key].add(
                "missing" if found is _MISSING else json.dumps(found, sort_keys=True)
            )
    varied = tuple(sorted(key for key, seen in values.items() if len(seen) > 1))
    return varied, bool(names)
