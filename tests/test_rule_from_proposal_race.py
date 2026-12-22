import threading

import pytest
from proposal_calls import decided_call
from race_threads import run_threads
from test_rule_from_proposal import ON_TEXT, accepted_twice, writer
from tools import search_tool

from reststroke.models import Rule
from reststroke.rules import from_proposal
from reststroke.rules.from_proposal import ProposalWrite, write_rule_from_proposal

pytestmark = pytest.mark.django_db(transaction=True)


def test_two_presses_at_the_same_time_on_one_proposal_write_one_rule(monkeypatch):
    tool = search_tool()
    accepted_twice(tool)
    decided_call(tool, {"q": "b"}, "accept", minutes=20)
    first, second = writer(tool, "first"), writer(tool, "second")
    meeting = threading.Barrier(2, timeout=1)
    read = from_proposal.read_proposals

    def read_after_meeting(locked):
        found = read(locked)
        try:
            meeting.wait()
        except threading.BrokenBarrierError:
            pass
        return found

    monkeypatch.setattr(from_proposal, "read_proposals", read_after_meeting)

    results = run_threads(
        lambda: write_rule_from_proposal(first, tool.pk, *ON_TEXT),
        lambda: write_rule_from_proposal(second, tool.pk, *ON_TEXT),
    )

    assert sorted(results) == [ProposalWrite.GONE, ProposalWrite.WRITTEN]
    assert Rule.objects.count() == 1
