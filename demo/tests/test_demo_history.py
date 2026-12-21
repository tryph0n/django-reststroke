from itertools import pairwise

import pytest
from django.core.management import call_command
from django.test import Client
from django.urls import reverse
from scripted_agent import script

from reststroke.calls.arrivals import receive_call
from reststroke.models import Agent, Call, Decision
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


def ask(tool, arguments, reference):
    return receive_call(
        agent_key=script.AGENT_KEY,
        requester="alice@entreprise.example",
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
    assert len({call.requester.email for call in calls}) >= 2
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


@pytest.fixture
def waiting_call(loaded):
    return Call.objects.get(agent=Agent.objects.get(name="assistant-relances"))


def test_the_call_of_the_second_agent_waits_because_its_tool_is_not_in_its_list(
    waiting_call,
):
    assert waiting_call.status == CallStatus.PENDING
    assert waiting_call.audit_entries.get(reason_code="agent_without_right")


def test_the_decision_page_of_that_call_shows_the_wait_text_and_the_alert(
    waiting_call,
):
    client = Client()
    client.login(username="dave@entreprise.example", password="demo")

    page = client.get(
        reverse("reststroke_inbox:decision", args=[waiting_call.pk])
    ).content.decode()

    assert "l’agent n’a pas le droit" in page.replace("&#x27;", "'")
    assert "Hors de la liste d’outils de l’agent" in page


def test_the_manager_sees_no_kind_first_with_the_send_then_the_credit_note_in_french(
    loaded,
):
    client = Client(headers={"Accept-Language": "fr"})
    client.login(username="bob@entreprise.example", password="demo")

    page = client.get(reverse("reststroke_inbox:list")).content.decode()

    assert "Sans type de travail" in page
    assert page.index("Sans type de travail") < page.index("Avoirs")
    assert page.index("send_message") < page.index("Avoirs")
    assert page.index("Avoirs") < page.index("issue_credit_note")


def test_the_held_call_has_the_kind_of_its_tool(waiting_call):
    assert waiting_call.kind.name == "Lecture de données"


def test_each_credit_note_of_the_history_keeps_its_outcome(loaded):
    outcomes = {
        call.arguments["amount"]: (call.status, call.decisions.first())
        for call in Call.objects.filter(tool__name="issue_credit_note")
        if call.session.reference == "demo-history"
    }

    assert {amount: status for amount, (status, _) in outcomes.items()} == {
        "15.00": CallStatus.ACCEPTED,
        "30.00": CallStatus.PENDING,
        "50.00": CallStatus.REFUSED,
        "80.00": CallStatus.ACCEPTED,
    }
    assert outcomes["15.00"][1].decided_by is None
    assert outcomes["15.00"][1].rule != ""
    assert outcomes["80.00"][1].decided_by.email == "dave@entreprise.example"
    assert outcomes["50.00"][1].decided_by.email == "dave@entreprise.example"
