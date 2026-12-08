from itertools import pairwise

import pytest
from django.core.management import call_command
from scripted_agent import script

from reststroke.calls.arrivals import receive_call
from reststroke.models import Call, Decision
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


def ask(tool, arguments, reference):
    return receive_call(
        agent_key=script.AGENT_KEY,
        requester="alice",
        server="billing",
        tool=tool,
        session_reference="session-1",
        origin_reference=reference,
        arguments=arguments,
    )


@pytest.fixture
def loaded():
    call_command("seed_demo", verbosity=0)


def test_the_history_has_calls_of_two_requesters_in_each_state(loaded):
    calls = Call.objects.select_related("requester")
    assert len({call.requester.username for call in calls}) >= 2
    waiting = calls.filter(status=CallStatus.PENDING)
    accepted = calls.filter(status=CallStatus.ACCEPTED)
    refused = calls.filter(status=CallStatus.REFUSED)
    by_rule = Decision.objects.exclude(rule="")
    by_person = Decision.objects.filter(rule="")
    assert waiting.exists()
    assert accepted.filter(decisions__in=by_rule).exists()
    assert accepted.filter(decisions__in=by_person).exists()
    assert refused.filter(decisions__in=by_rule).exists()
    assert refused.filter(decisions__in=by_person).exists()


def test_each_history_call_has_its_fingerprint_and_an_audit_entry_for_its_status(
    loaded,
):
    assert Call.objects.exists()
    for call in Call.objects.all():
        assert call.fingerprint == call.compute_fingerprint()
        entries = list(call.audit_entries.all())
        assert entries[0].old_status == ""
        for before, after in pairwise(entries):
            assert after.old_status == before.new_status
        assert entries[-1].new_status == call.status


def test_a_send_to_the_company_domain_records_no_observation(loaded):
    call = ask(
        "send_message",
        {"to": "alice@entreprise.example", "subject": "Liste", "body": "Bonjour"},
        "origin-1",
    )

    assert not call.audit_entries.filter(reason_code="observed_refuse").exists()
