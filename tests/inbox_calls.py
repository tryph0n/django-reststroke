from datetime import timedelta

from django.test import override_settings
from django.utils import timezone
from inbox_helpers import arrive
from tools import person

from reststroke.calls.decisions import decide
from reststroke.calls.expiries import expire_calls
from reststroke.calls.forwards import forward_call
from reststroke.models import Agent, Call, Decision, Tool
from reststroke.statuses import CallStatus


def accepted_by(call, user):
    decide(
        call, user, Decision.Outcome.ACCEPTED, fingerprint=call.compute_fingerprint()
    )


def waiting_again(call):
    Call.objects.filter(pk=call.pk).update(arguments={"query": "changed-7f3a"})
    assert forward_call(call.pk)[0].status == CallStatus.PENDING


def refused_at_arrival(known, tool, decider):
    Agent.objects.get().requesters.set([person("elsewhere")])
    return arrive(known, answer="no")


def refused_above_the_daily_limit(known, tool, decider):
    """Refuse at arrival a call above the rights of ``known``, whom the list
    names, with the code of the daily limit."""
    with override_settings(RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT=0):
        return arrive(known, answer="no")


def refused_before_the_forward(known, tool, decider):
    call = arrive(known)
    accepted_by(call, decider)
    Tool.objects.filter(pk=tool.pk).update(arguments={})
    assert forward_call(call.pk)[0].status == CallStatus.REFUSED
    return call


def expired_after_an_acceptance(known, tool, decider):
    call = arrive(known)
    accepted_by(call, decider)
    waiting_again(call)
    Call.objects.filter(pk=call.pk).update(
        deadline=timezone.now() - timedelta(seconds=1)
    )
    assert expire_calls() == 1
    return call
