"""Write the waiting text of a rule from a proposal."""

from enum import StrEnum

from django.contrib.auth.models import AbstractUser
from django.db import transaction

from reststroke.models import Rule, RuleText, Tool, WaitingRuleText
from reststroke.rights import can_write_proposed_rule, covers_proposals
from reststroke.rules.new_rule import save_new_rule
from reststroke.rules.proposal_address import find_proposal
from reststroke.rules.proposals import read_proposals


class ProposalWrite(StrEnum):
    """What ``write_rule_from_proposal()`` did."""

    WRITTEN = "written"
    GONE = "gone"
    ABOVE = "above"
    FORBIDDEN = "forbidden"


def write_rule_from_proposal(
    person: AbstractUser, tool_id: int, token: str
) -> ProposalWrite:
    """Write a rule for every requester from a proposal, in observation mode.

    The tool row is locked (``FOR NO KEY UPDATE``, as ``make_personal_rule()``
    does; no call is locked, so the order of ADR-004 holds), and then the
    function reads again what the page showed: the rights and the permission
    of the person (``can_write_proposed_rule()``), the highest level of the
    calls that the proposals read (``covers_proposals()``) and the proposals.
    The proposal comes from the token of its address (``find_proposal()``), so
    the value of the argument never comes back from the browser. It writes
    nothing unless the exact proposal is still on the list. The
    lock stays while the proposals are computed, because the check that no rule
    holds the same text and the write must not be separated: two presses at the
    same time then write one rule. The rule and its waiting text are written
    together, in one transaction, and the text starts in "observation" mode. A
    second person (or its author, when a superuser) activates it as for every
    rule text, and the activation keeps the mode, so the rule still decides no
    call. A new text in mode "active", activated in turn, makes the rule decide.

    Args:
        person: The person who presses the button, and the author of the text.
        tool_id: The pk of the tool.
        token: The token of the address of the proposal
            (``proposal_token()``).

    Returns:
        ``FORBIDDEN`` when the tool does not exist or the person lacks one of
        the two rights or the permission to add a rule; ``ABOVE`` when the right
        of the person to decide the tool is below the highest level of the calls
        that the proposals read, whatever the proposals are; ``GONE`` when the
        proposal is no longer on the list; else ``WRITTEN``.
    """
    with transaction.atomic():
        tool = Tool.objects.select_for_update(no_key=True).filter(pk=tool_id).first()
        if tool is None or not can_write_proposed_rule(person, tool):
            return ProposalWrite.FORBIDDEN
        read = read_proposals(tool)
        if not covers_proposals(person, tool, read.level):
            return ProposalWrite.ABOVE
        proposal = find_proposal(tool_id, token, read)
        if proposal is None:
            return ProposalWrite.GONE
        rule = Rule(tool=tool)
        waiting = WaitingRuleText(
            rule=rule,
            author=person,
            effect=proposal.effect,
            argument=proposal.argument,
            value=proposal.value,
            comparison=RuleText.Comparison.EXACT,
            mode=RuleText.Mode.OBSERVATION,
        )
        save_new_rule(rule, waiting)
        return ProposalWrite.WRITTEN
