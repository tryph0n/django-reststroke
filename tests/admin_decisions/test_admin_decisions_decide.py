import re

import pytest
from admin_decisions_helpers import (
    accept_url,
    arrive,
    change_url,
    last_entry,
    page_fingerprint,
    page_levels,
    page_messages,
    refuse_url,
    refused_message,
)
from arrival_requests import get_answer
from django.contrib import messages
from django.urls import reverse
from tools import client_of

from reststroke.calls.decisions import FINGERPRINT_MISMATCH
from reststroke.models import AuditEntry, Call, Decision
from reststroke.statuses import CallStatus
from reststroke.utils.codes import DEADLINE_PASSED

pytestmark = pytest.mark.django_db


DEADLINE_MESSAGE = (
    "La date limite de cet appel est passée\u00a0: il ne peut pas être accepté, "
    "seulement refusé."
)


def test_a_person_with_the_right_accepts_a_call(call, decider):
    client = client_of(decider)
    fingerprint = page_fingerprint(client.get(accept_url(call)))
    response = client.post(accept_url(call), {"fingerprint": fingerprint})
    assert response.status_code == 302
    assert response.url == change_url(call)
    assert page_messages(response) == [f"Appel {call.pk} accepté."]
    assert page_levels(response) == [messages.SUCCESS]
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    decision = Decision.objects.get()
    assert decision.outcome == Decision.Outcome.ACCEPTED
    assert decision.decided_by == decider
    assert decision.reason == ""
    assert decision.fingerprint == call.compute_fingerprint()


def test_a_refusal_stores_the_text_and_the_agent_gets_only_the_code(call, decider):
    client = client_of(decider)
    fingerprint = page_fingerprint(client.get(refuse_url(call)))
    reason = "  Out of scope\n"
    response = client.post(
        refuse_url(call), {"fingerprint": fingerprint, "reason": reason}
    )
    assert page_messages(response) == [refused_message(call)]
    assert page_levels(response) == [messages.SUCCESS]
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    decision = Decision.objects.get()
    assert (decision.reason_code, decision.reason) == ("other", reason)
    answer = get_answer(call.pk)
    assert answer.json() == {
        "call": str(call.pk),
        "answer": "no",
        "reason": "other",
    }


REASON_NEEDED_MESSAGE = "Un motif est nécessaire pour refuser un appel."


@pytest.mark.parametrize(
    "data",
    [{"reason": ""}, {"reason": " \n\t "}],
    ids=["empty", "spaces-only"],
)
def test_a_refusal_without_a_reason_stores_nothing(call, decider, data):
    entries = AuditEntry.objects.count()
    response = client_of(decider).post(
        refuse_url(call), {"fingerprint": call.compute_fingerprint(), **data}
    )
    assert response.status_code == 200
    assert response.context["refusal_form"]["reason"].value() == data["reason"]
    assert response.context["fingerprint"] == call.compute_fingerprint()
    [message] = page_messages(response)
    assert message.startswith("Rien n’est envoyé\u00a0: écrivez un motif pour refuser.")
    page = response.content.decode()
    assert "<title>Erreur\u00a0: " in page
    assert REASON_NEEDED_MESSAGE in page
    assert page_levels(response) == [messages.ERROR]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert AuditEntry.objects.count() == entries


def test_a_refused_reason_gives_the_access_refusal_or_the_page_of_a_decided_call(
    call, decider, viewer
):
    entries = AuditEntry.objects.count()
    blank = {"fingerprint": call.compute_fingerprint(), "reason": "  "}

    assert client_of(viewer).post(refuse_url(call), blank).status_code == 403

    Call.objects.filter(pk=call.pk).update(status=CallStatus.REFUSED)
    response = client_of(decider).post(refuse_url(call), blank)

    assert response.status_code == 302
    assert response.url == change_url(call)
    assert page_messages(response)[-1] == "Cet appel n’attend plus de décision."
    assert not Decision.objects.exists()
    assert AuditEntry.objects.count() == entries


def test_the_refusal_form_warns_where_the_reason_goes(call, decider):
    page = client_of(decider).get(refuse_url(call)).content.decode()
    assert "Attention\u00a0: reststroke renvoie ce motif à l’agent" in page
    assert re.search(r'<textarea[^>]*name="reason"[^>]*required', page)
    assert re.search(r'<p[^>]*id="id_reason_helptext"', page)


def test_a_call_past_its_deadline_has_only_the_refuse_link(known, decider, settings):
    settings.RESTSTROKE_DEADLINE_SECONDS = 0
    call = arrive()
    client = client_of(decider)

    page = client.get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) in page
    response = client.get(accept_url(call))
    assert response.url == change_url(call)
    assert page_messages(response) == [DEADLINE_MESSAGE]

    response = client_of(decider).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.url == change_url(call)
    assert page_messages(response) == [
        "Rien n’est envoyé\u00a0: la date limite est passée."
    ]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert last_entry(call).reason_code == DEADLINE_PASSED


def test_the_accept_page_ignores_a_reason(call, decider):
    response = client_of(decider).post(
        accept_url(call),
        {"fingerprint": call.compute_fingerprint(), "reason": "sneaky"},
    )
    assert page_messages(response) == [f"Appel {call.pk} accepté."]
    assert Decision.objects.get().reason == ""


def test_a_decision_concerns_only_its_call(known, decider):
    first = arrive(arguments={"query": "first"})
    second = arrive(arguments={"query": "second"})
    client = client_of(decider)
    response = client.post(
        accept_url(first), {"fingerprint": second.compute_fingerprint()}
    )
    assert page_messages(response)
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == second.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert last_entry(first).reason_code == FINGERPRINT_MISMATCH
    client.post(accept_url(first), {"fingerprint": first.compute_fingerprint()})
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == CallStatus.ACCEPTED
    assert second.status == CallStatus.PENDING
    assert Decision.objects.get().call == first


def test_the_list_of_calls_has_no_bulk_action(call, admin_client):
    response = admin_client.get(reverse("admin:reststroke_call_changelist"))
    assert response.status_code == 200
    assert 'name="action"' not in response.content.decode()


def test_a_first_acceptance_of_a_call_that_needs_two_says_that_it_waits(call, decider):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    client = client_of(decider)
    fingerprint = page_fingerprint(client.get(accept_url(call)))

    response = client.post(accept_url(call), {"fingerprint": fingerprint})

    assert page_messages(response) == [
        ("Votre accord est noté. L’appel attend encore 1 accord.")
    ]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
