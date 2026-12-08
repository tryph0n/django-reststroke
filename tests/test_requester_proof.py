import html

import pytest
from django.urls import reverse
from inbox_helpers import arrive, url
from requesters import make_known
from tools import client_of, person, search_tool

from reststroke.models import Call

pytestmark = pytest.mark.django_db

TEXTS = {
    Call.RequesterProof.NAMED: "nommé par l'agent",
    Call.RequesterProof.PROVEN: "prouvé par une connexion",
}


@pytest.fixture
def pending_call():
    tool = search_tool()
    known = make_known(tool, call_right=False)
    return arrive(known), person("decider", tool)


def with_proof(call, proof):
    Call.objects.filter(pk=call.pk).update(requester_proof=proof)


def test_a_call_is_named_by_the_agent_unless_the_arrival_says_otherwise(pending_call):
    call, _ = pending_call
    assert call.requester_proof == Call.RequesterProof.NAMED


@pytest.mark.parametrize("proof", list(TEXTS))
def test_the_proof_shows_in_the_list_the_decision_page_and_the_admin(
    pending_call, admin_client, proof
):
    call, decider = pending_call
    with_proof(call, proof)
    other = TEXTS[next(p for p in TEXTS if p != proof)]
    pages = [
        client_of(decider).get(reverse("reststroke_inbox:list")),
        client_of(decider).get(url("decision", call)),
        admin_client.get(reverse("admin:reststroke_call_changelist")),
        admin_client.get(reverse("admin:reststroke_call_change", args=[call.pk])),
    ]
    for page in pages:
        content = html.unescape(page.content.decode())
        assert TEXTS[proof] in content
        assert other not in content


def test_two_calls_that_differ_only_in_the_proof_have_the_same_fingerprint(
    pending_call,
):
    call, _ = pending_call
    named = call.compute_fingerprint()
    with_proof(call, Call.RequesterProof.PROVEN)
    call.refresh_from_db()
    assert call.compute_fingerprint() == named == call.fingerprint
