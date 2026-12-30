"""Property tests: the guarantees of a call hold in any order of steps.

An agent that is not trusted picks its own order: it calls again after a
refusal, comes back twice for one call, or comes back after the deadline.
Each test draws a sequence of steps, runs the services directly (no agent, no
gate), and checks the guarantees after each step. Hypothesis runs each sequence
in its own transaction (``hypothesis.extra.django.TestCase``), so no call, rule
or decision of one sequence is visible in the next one. The examples are fixed
(``derandomize=True``), so a run of the suite gives the same result each time.
"""

from collections import Counter
from datetime import timedelta

import pytest
from agents import agent_key
from arrival_requests import change_arguments
from django.utils import timezone
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st
from hypothesis.extra.django import TestCase
from requesters import make_known
from rules import rule_in_force
from tools import person, search_tool

from reststroke.calls.arrivals import receive_call
from reststroke.calls.decisions import DecisionRefused, decide
from reststroke.calls.expiries import expire_calls
from reststroke.calls.forwards import forward_call
from reststroke.models import AuditEntry, Call, Decision, Rule
from reststroke.statuses import CALL_TRANSITIONS, CallStatus
from reststroke.utils.days import day_of

ARRIVE = "arrive"
ARRIVE_AGAIN = "arrive_again"
ACCEPT = "accept"
ACCEPT_STALE = "accept_stale"
REFUSE = "refuse"
CHANGE = "change"
FORWARD = "forward"
EXPIRE = "expire"
STEPS = (ARRIVE, ARRIVE_AGAIN, ACCEPT, ACCEPT_STALE, REFUSE, CHANGE, FORWARD, EXPIRE)

# A step and the index of the call that it acts on, among the calls so far.
SEQUENCES = st.lists(
    st.tuples(st.sampled_from(STEPS), st.integers(min_value=0, max_value=7)),
    min_size=4,
    max_size=12,
)
PROPERTY_TESTS = settings(
    max_examples=40,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)

# From the most closed answer of an arrival to the most open one.
OPENNESS = {CallStatus.REFUSED: 0, CallStatus.PENDING: 1, CallStatus.ACCEPTED: 2}
FINAL_BY_REFUSAL = (CallStatus.REFUSED, CallStatus.EXPIRED)
# Smaller than the 13 arrivals that a sequence can draw: the budget runs out.
DAILY_BUDGET = 1


class Run:
    """One sequence of steps on one tool, with what the checks need to remember.

    The checks read the stored calls and keep their own record of what each step
    gave: the status of each call, the fingerprint of its last acceptance, the
    forwards that passed.
    """

    def __init__(self, effect, daily_budget=None):
        tool = search_tool()
        make_known(tool)
        self.decider = person("decider", tool)
        if effect is not None:
            rule_in_force(tool, effect, daily_budget=daily_budget)
        self.day = day_of(timezone.now())
        self.calls = []
        self.statuses = {}
        self.arrival_fingerprints = {}
        self.last_accepted = {}
        self.arrival_openness = []
        self.forwards = Counter()
        self.changes = 0

    def play(self, step, index):
        """Run one step on the call ``index`` (counted among the calls so far)."""
        if step in (ARRIVE, ARRIVE_AGAIN):
            self.arrive(again=step == ARRIVE_AGAIN)
        elif step == EXPIRE:
            self.expire()
        elif self.calls:
            pk = self.calls[index % len(self.calls)]
            {
                ACCEPT: self.accept,
                ACCEPT_STALE: self.accept_stale,
                REFUSE: self.refuse,
                CHANGE: self.change,
                FORWARD: self.forward,
            }[step](pk)

    def arrive(self, again):
        """The call arrives; ``again`` sends the origin reference of the first one."""
        origin = "origin-first" if again else f"origin-{len(self.calls)}"
        call = receive_call(
            agent_key=agent_key("assistant"),
            requester="requester",
            server="docs",
            tool="search",
            session_reference="session-1",
            origin_reference=origin,
            arguments={"query": "arguments-7f3a"},
        )
        self.calls.append(call.pk)
        self.statuses[call.pk] = call.status
        self.arrival_fingerprints[call.pk] = call.fingerprint
        self.arrival_openness.append(OPENNESS[call.status])
        if call.status == CallStatus.ACCEPTED:
            self.last_accepted[call.pk] = call.fingerprint

    def accept(self, pk):
        """A person accepts with the fingerprint of the call as stored now."""
        self.accept_with(pk, Call.objects.get(pk=pk).compute_fingerprint())

    def accept_stale(self, pk):
        """A person accepts with the fingerprint that they read at the arrival."""
        self.accept_with(pk, self.arrival_fingerprints[pk])

    def accept_with(self, pk, fingerprint):
        try:
            decision = decide(
                Call.objects.get(pk=pk),
                self.decider,
                Decision.Outcome.ACCEPTED,
                fingerprint=fingerprint,
            )
        except DecisionRefused:
            return
        self.last_accepted[pk] = decision.fingerprint

    def refuse(self, pk):
        """A person refuses with the fingerprint of the call as stored now."""
        try:
            decide(
                Call.objects.get(pk=pk),
                self.decider,
                Decision.Outcome.REFUSED,
                fingerprint=Call.objects.get(pk=pk).compute_fingerprint(),
                reason_code="not_requested",
            )
        except DecisionRefused:
            pass

    def change(self, pk):
        """The stored call changes, as after an acceptance."""
        self.changes += 1
        change_arguments(Call.objects.get(pk=pk), {"query": f"changed-{self.changes}"})

    def forward(self, pk):
        """The gate forwards; a forward that passes is checked against the acceptance."""
        stored = Call.objects.get(pk=pk).compute_fingerprint()
        _, forwarded = forward_call(pk)
        if forwarded:
            self.forwards[pk] += 1
            assert stored == self.last_accepted.get(pk), (
                "property 2: the call was forwarded as stored with a fingerprint"
                " that is not the one of its last acceptance"
            )

    def expire(self):
        """The deadline of each waiting call passes, and the expiry runs."""
        Call.objects.filter(status=CallStatus.PENDING).update(
            deadline=timezone.now() - timedelta(seconds=1)
        )
        expire_calls()

    def check_after_the_step(self):
        """Check properties 1 and 2 on every call that the sequence made."""
        for pk in self.calls:
            call = Call.objects.get(pk=pk)
            before = self.statuses[pk]
            assert call.status == before or call.status in CALL_TRANSITIONS.get(
                before, ()
            ), f"a call went from {before} to {call.status}"
            self.statuses[pk] = call.status
            if call.status in FINAL_BY_REFUSAL:
                self.check_final(call)
            assert self.forwards[pk] <= 1, "property 2: forwarded twice"
            forward_entries = AuditEntry.objects.filter(
                call=call,
                old_status=CallStatus.ACCEPTED,
                new_status=CallStatus.FORWARDED,
            )
            assert len(forward_entries) <= 1, "property 2: two audit entries of forward"
            for entry in forward_entries:
                assert entry.fingerprint == self.last_accepted.get(pk), (
                    "property 2: the entry of the forward holds a fingerprint that is"
                    " not the one of the last acceptance"
                )

    def check_final(self, call):
        """Check that a refused or expired call is not forwarded, nor accepted."""
        with pytest.raises(DecisionRefused):
            decide(
                call,
                self.decider,
                Decision.Outcome.ACCEPTED,
                fingerprint=call.compute_fingerprint(),
            )
        stored, forwarded = forward_call(call.pk)
        assert not forwarded, "property 1: a refused or expired call was forwarded"
        assert stored.status == call.status, (
            "property 1: the status of a final call changed"
        )

    def check_arrivals_never_open_up(self):
        """Check property 3: an arrival is never more open than the one before it.

        The check holds for one day: a sequence that crosses midnight starts a new
        budget, so Hypothesis drops it.
        """
        assume(day_of(timezone.now()) == self.day)
        pairs = zip(self.arrival_openness, self.arrival_openness[1:], strict=False)
        for earlier, later in pairs:
            assert later <= earlier, (
                f"property 3: the answers at arrival were {self.arrival_openness}"
            )


def play_and_check(steps, effect, daily_budget=None):
    """Play a first arrival, then ``steps``, under the rule of ``effect``, and check them.

    ``effect`` None means no rule.
    """
    run = Run(effect, daily_budget)
    run.play(ARRIVE, 0)
    run.check_after_the_step()
    for step, index in steps:
        run.play(step, index)
        run.check_after_the_step()
    run.check_arrivals_never_open_up()


class CallSequenceTests(TestCase):
    @PROPERTY_TESTS
    @given(steps=SEQUENCES)
    def test_the_guarantees_hold_in_any_order_of_steps_with_no_rule(self, steps):
        play_and_check(steps, effect=None)

    @PROPERTY_TESTS
    @given(steps=SEQUENCES)
    def test_the_guarantees_hold_in_any_order_of_steps_with_an_accept_rule_and_a_budget(
        self, steps
    ):
        play_and_check(steps, Rule.Effect.ACCEPT, DAILY_BUDGET)

    @PROPERTY_TESTS
    @given(steps=SEQUENCES)
    def test_the_guarantees_hold_in_any_order_of_steps_with_a_refuse_rule(self, steps):
        play_and_check(steps, Rule.Effect.REFUSE)
