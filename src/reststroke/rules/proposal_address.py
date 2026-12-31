"""The address of a proposal of a rule, which holds no value.

A proposal has no number: ``read_proposals()`` computes it at each load. Its
address is a keyed hash of what makes it, so that the address finds it again
and tells nothing of its argument or its text. An address goes to the logs of
the web server and to the history of the browser, and a short text can be
guessed from a plain hash; without ``SECRET_KEY`` it cannot be.
"""

import json

from django.utils.crypto import constant_time_compare, salted_hmac

from reststroke.rules.proposals import Proposal, ProposalsRead

_SALT = "reststroke.rules.proposal_address"


def proposal_token(tool_id: int, proposal: Proposal) -> str:
    """Return the address token of the proposal of a tool.

    The token is the HMAC-SHA256 (hex, 64 characters) of the tool, the effect,
    the argument and the text, written as one JSON list so that no two different
    quadruples give the same input ("ab" and "c" is not "a" and "bc"). It changes
    when ``SECRET_KEY`` changes: an address kept before then finds nothing.

    Args:
        tool_id: The pk of the tool.
        proposal: The proposal.
    """
    message = json.dumps(
        [tool_id, proposal.effect, proposal.argument, proposal.value],
        ensure_ascii=True,
    )
    return salted_hmac(_SALT, message, algorithm="sha256").hexdigest()


def find_proposal(tool_id: int, token: str, read: ProposalsRead) -> Proposal | None:
    """Return the proposal of a tool that an address token names, or None.

    This is the one way to find a proposal again: it is gone when no proposal of
    ``read`` has this token, whatever the reason (the calls changed, a rule now
    holds the text, the token is invented). The caller checks the rights and the
    level of the reader before it uses the answer, because the answer of a
    reader below the level would tell something of a call that they cannot open.

    Args:
        tool_id: The pk of the tool.
        token: The token of the address.
        read: The proposals of the tool, as ``read_proposals()`` gave them.
    """
    for proposal in read.proposals:
        if constant_time_compare(proposal_token(tool_id, proposal), token):
            return proposal
    return None
