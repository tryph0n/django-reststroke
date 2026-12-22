"""Calls that persons decided, written as rows, for the tests of the proposals of rules."""

from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from agents import make_agent
from django.contrib.auth import get_user_model
from tools import person, sign_in_filter

from reststroke.models import AgentSession, Call, Decision, ToolReview

START = datetime(2026, 6, 1, 9, 0, tzinfo=ZoneInfo("UTC"))
OUTCOME = {"accept": Decision.Outcome.ACCEPTED, "refuse": Decision.Outcome.REFUSED}


def known(name):
    """Return the person ``name``, made on the first call."""
    found = get_user_model().objects.filter(**sign_in_filter(name)).first()
    return found or person(name)


def decided_call(
    tool, arguments, effect="accept", by=None, minutes=0, requester=None, **fields
):
    """Make a call to ``tool`` that ``by`` decided, and return it.

    The call arrived ``minutes`` after ``START`` and was decided one minute
    later; an acceptance holds the fingerprint of the call as stored. ``by`` is
    the person ``decider`` by default; the requester is ``requester``.
    """
    agent = make_agent(name=f"agent-{uuid4().hex}")
    call = Call.objects.create(
        agent=agent,
        requester=requester or known("requester"),
        tool=tool,
        tool_name=tool.name,
        server_name=tool.server,
        arguments=arguments,
        session=AgentSession.objects.create(agent=agent, reference=uuid4().hex),
        origin_reference="o",
        created_at=START + timedelta(minutes=minutes),
        **fields,
    )
    call.fingerprint = call.compute_fingerprint()
    call.save(update_fields=["fingerprint"])
    decide_as(call, effect, by or known("decider"), minutes + 1)
    return call


def decide_as(call, effect, by, minutes, fingerprint=None):
    """Write the decision of ``by``, ``minutes`` after ``START``, and return it."""
    if fingerprint is None:
        fingerprint = call.fingerprint if effect == "accept" else ""
    return Decision.objects.create(
        call=call,
        outcome=OUTCOME[effect],
        decided_by=by,
        decided_at=START + timedelta(minutes=minutes),
        fingerprint=fingerprint,
    )


def review_at(tool, minutes, by):
    """Write a review of ``tool`` ``minutes`` after ``START``."""
    return ToolReview.objects.create(
        tool=tool,
        created_at=START + timedelta(minutes=minutes),
        server_name=tool.server,
        tool_name=tool.name,
        actor=by,
        fingerprint="a" * 64,
    )
