from datetime import timedelta

from arrival_requests import change_arguments
from django.test import override_settings
from django.utils import timezone
from inbox_helpers import arrive
from rules import rule_in_force
from tools import person

from reststroke.calls.decisions import decide
from reststroke.calls.expiries import expire_calls
from reststroke.calls.forwards import forward_call
from reststroke.calls.precedents import Precedents
from reststroke.calls.value_copy import value_to_copy
from reststroke.models import Agent, AuditEntry, Call, Decision, Rule, Tool
from reststroke.models.base import _allow_purge
from reststroke.statuses import CallStatus


def copy_to_type(user, call):
    """Return the text that ``user`` types to accept the call, or None for no copy."""
    return value_to_copy(call, Precedents(user, [call]).has_precedent()).text


def accepted_by(call, user):
    """Accept the call as ``user``, with the copy that its main argument asks for.

    The one place where the older tests give the copy of ``value_to_copy()``; a
    test of the copy itself types a literal text.
    """
    decide(
        call,
        user,
        Decision.Outcome.ACCEPTED,
        fingerprint=call.compute_fingerprint(),
        copied_value=copy_to_type(user, call),
    )


def expires_in(call, hours):
    """Set the deadline of a call to this many hours from now, or to none."""
    deadline = None if hours is None else timezone.now() + timedelta(hours=hours)
    Call.objects.filter(pk=call.pk).update(deadline=deadline)


def waiting_again(call):
    change_arguments(call)
    assert forward_call(call.pk)[0].status == CallStatus.PENDING


def refused_by_another_person(known, tool, decider):
    call = arrive()
    decide(
        call,
        person("other", tool),
        Decision.Outcome.REFUSED,
        "Too late",
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )
    return call


def refused_by_a_rule(known, tool, decider):
    rule_in_force(tool, Rule.Effect.REFUSE, pk=12)
    return arrive(answer="no")


def refused_at_arrival(known, tool, decider):
    Agent.objects.get().requesters.set([person("elsewhere")])
    return arrive(answer="no")


def refused_with_no_entry_left(known, tool, decider):
    call = refused_at_arrival(known, tool, decider)
    with _allow_purge():
        AuditEntry.objects.filter(call=call).delete()
    return call


def refused_above_the_daily_limit(known, tool, decider):
    """Refuse at arrival a call above the rights of ``known``, whom the list
    names, with the code of the daily limit."""
    with override_settings(RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT=0):
        return arrive(answer="no")


def refused_before_the_forward(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    Tool.objects.filter(pk=tool.pk).update(arguments={})
    assert forward_call(call.pk)[0].status == CallStatus.REFUSED
    return call


def expired_after_an_acceptance(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    waiting_again(call)
    Call.objects.filter(pk=call.pk).update(
        deadline=timezone.now() - timedelta(seconds=1)
    )
    assert expire_calls() == 1
    return call


def forwarded_by_the_reader(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def accepted_not_forwarded(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    return call
