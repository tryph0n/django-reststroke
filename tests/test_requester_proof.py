import asyncio
import html

import pytest
from arrival_requests import arrival_body, arrived_call, post_arrival
from django.urls import reverse
from gate_keys import GATE_KEY, HANDLE_SECRET
from inbox_helpers import arrive, url
from requesters import make_known
from tools import client_of, person, search_tool, sign_in_filter

from reststroke.calls.arrivals import REQUESTER_NOT_ALLOWED
from reststroke.gate.client import send_call
from reststroke.gate.config import GateConfig
from reststroke.models import Agent, AgentSession, AuditEntry, Call
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

TEXTS = {
    Call.RequesterProof.NAMED: "nommé par l’agent",
    Call.RequesterProof.PROVEN: "prouvé par une connexion",
}


@pytest.fixture
def pending_call():
    tool = search_tool()
    make_known(tool, call_right=False)
    return arrive(), person("decider", tool)


def with_proof(call, proof):
    Call.objects.filter(pk=call.pk).update(requester_proof=proof)


@pytest.mark.parametrize("proof", list(TEXTS))
def test_the_proof_shows_in_the_list_the_decision_pages_and_the_admin(
    pending_call, admin_client, proof
):
    call, decider = pending_call
    with_proof(call, proof)
    other = TEXTS[next(p for p in TEXTS if p != proof)]
    pages = [
        client_of(decider).get(reverse("reststroke_inbox:list")),
        admin_client.get(reverse("admin:reststroke_call_changelist")),
        admin_client.get(reverse("admin:reststroke_call_change", args=[call.pk])),
        admin_client.get(reverse("admin:reststroke_call_accept", args=[call.pk])),
        admin_client.get(reverse("admin:reststroke_call_refuse", args=[call.pk])),
    ]
    for page in pages:
        assert page.status_code == 200
        content = html.unescape(page.content.decode())
        assert TEXTS[proof] in content
        assert other not in content
    for decision_page in (pages[3], pages[4]):
        assert html.unescape(decision_page.content.decode()).count(TEXTS[proof]) == 1


@pytest.mark.parametrize(
    ("proof", "line"),
    [
        (Call.RequesterProof.PROVEN, "Connexion de requester vérifiée"),
        (Call.RequesterProof.NAMED, "demandeur requester (nommé par l’agent)"),
    ],
)
def test_the_page_of_a_waiting_call_says_how_the_requester_is_known(
    pending_call, proof, line
):
    call, decider = pending_call
    with_proof(call, proof)

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert line in html.unescape(page)
    assert (proof == Call.RequesterProof.PROVEN) is ("vérifiée" in page)


def test_two_calls_that_differ_only_in_the_proof_have_the_same_fingerprint(
    pending_call,
):
    call, _ = pending_call
    named = call.compute_fingerprint()
    with_proof(call, Call.RequesterProof.PROVEN)
    call.refresh_from_db()
    assert call.compute_fingerprint() == named == call.fingerprint


@pytest.mark.parametrize(
    ("changes", "proof"),
    [
        ({"requester_proven": True}, Call.RequesterProof.PROVEN),
        ({"requester_proven": False}, Call.RequesterProof.NAMED),
        ({}, Call.RequesterProof.NAMED),
    ],
    ids=["true", "false", "no key"],
)
def test_the_arrival_stores_the_proof_that_the_gate_says(pending_call, changes, proof):
    arrived_call(**changes)

    assert Call.objects.latest("pk").requester_proof == proof


def test_a_proven_flag_that_is_not_a_boolean_stores_nothing(pending_call):
    models = (Call, AgentSession, AuditEntry)
    before = [model.objects.count() for model in models]

    response = post_arrival(requester_proven=1, origin_reference="origin-2")

    assert response.status_code == 422
    assert response.json() == {"error": "invalid_field", "field": "requester_proven"}
    assert [model.objects.count() for model in models] == before


def test_a_proven_requester_outside_the_list_or_unknown_gets_not_allowed(
    pending_call, live_server
):
    Agent.objects.get().requesters.clear()
    config = GateConfig(
        reststroke_url=live_server.url + "/reststroke/",
        reststroke_key=GATE_KEY,
        handle_secret=HANDLE_SECRET,
        time_limit=10.0,
    )

    answers = {
        name: asyncio.run(
            send_call(config, arrival_body(requester=name, requester_proven=True))
        )
        for name in ("requester", "ghost")
    }

    assert [(a.answer, a.reason) for a in answers.values()] == [
        ("no", "not_allowed")
    ] * 2
    call = Call.objects.get(
        origin_reference="origin-1", **sign_in_filter("requester", "requester__")
    )
    assert call.status == CallStatus.REFUSED
    assert call.requester_proof == Call.RequesterProof.PROVEN
    assert call.audit_entries.get().reason_code == REQUESTER_NOT_ALLOWED
    assert not Call.objects.filter(**sign_in_filter("ghost", "requester__")).exists()
