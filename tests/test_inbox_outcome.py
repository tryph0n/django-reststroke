import pytest
from django.urls import reverse
from inbox_calls import accepted_by, refused_before_the_forward
from inbox_helpers import arrive, url
from requesters import make_known
from tools import client_of, person, search_tool

from reststroke.calls.forwards import forward_call
from reststroke.models import Call
from reststroke.pages.decision_view import status_text
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

UNKNOWN_TEXT = "Transmis · Inconnu (l’appel a pu s’exécuter ou non)"
CASES = [
    ("succeeded", "Transmis · Réussi"),
    ("failed", "Transmis · Échoué"),
    ("unknown", UNKNOWN_TEXT),
    ("", "Transmis · Pas encore signalé"),
]


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def forwarded_with(outcome, decider):
    call = arrive()
    accepted_by(call, decider)
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    Call.objects.filter(pk=call.pk).update(outcome=outcome)
    return call


@pytest.mark.parametrize(
    ("status", "outcome", "text"),
    [
        (CallStatus.PENDING, "", "En attente"),
        (CallStatus.ACCEPTED, "", "Accepté"),
        (CallStatus.REFUSED, "", "Refusé"),
        (CallStatus.EXPIRED, "", "Expiré"),
        *[(CallStatus.FORWARDED, outcome, text) for outcome, text in CASES],
    ],
)
def test_only_a_forwarded_call_has_an_outcome_in_its_status_text(status, outcome, text):
    assert status_text(Call(status=status, outcome=outcome)) == text


@pytest.mark.parametrize(("outcome", "text"), CASES)
def test_the_page_of_a_forwarded_call_tells_the_outcome_and_keeps_the_stamp(
    known, decider, outcome, text
):
    call = forwarded_with(outcome, decider)

    page = client_of(decider).get(url("decision", call)).content.decode()

    wording = text.partition(" · ")[2]
    assert f"Résultat de l’appel : {wording}." in page
    assert 'reststroke-stamp reststroke-stamp-accepted">Accepté</p>' in page
    assert ("Vérifiez dans l’outil" in page) == (outcome == "unknown")
    assert ("reststroke-status-succeeded" in page) == (outcome == "succeeded")


def pending(known, tool, decider):
    return arrive()


def accepted(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    return call


@pytest.mark.parametrize(
    "build", [pending, accepted, refused_before_the_forward], ids=lambda f: f.__name__
)
def test_a_call_that_was_not_forwarded_shows_no_outcome_on_its_page(
    known, tool, decider, build
):
    call = build(known, tool, decider)

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert "Résultat de l’appel" not in page


@pytest.mark.parametrize(("outcome", "text"), CASES)
def test_the_lists_and_the_earlier_calls_give_the_four_cases(
    known, decider, outcome, text
):
    forwarded = forwarded_with(outcome, decider)
    viewed = arrive()

    [earlier] = (
        client_of(decider)
        .get(url("decision", viewed))
        .context["decision_view"]
        .earlier_calls
    )
    pages = {
        "decided": client_of(decider).get(reverse("reststroke_inbox:decided")),
        "mine": client_of(known).get(reverse("reststroke_inbox:mine")),
        "history": client_of(decider).get(
            reverse("reststroke_inbox:tool_history", args=[forwarded.tool_id])
        ),
    }

    assert earlier.status == text
    for name, response in pages.items():
        assert text in response.content.decode().replace("&#x27;", "'"), name


def test_decided_calls_gives_the_status_of_a_call_refused_after_its_acceptance(
    known, tool, decider
):
    call = refused_before_the_forward(known, tool, decider)

    [row] = client_of(decider).get(reverse("reststroke_inbox:decided")).context["rows"]

    assert (row.decision.call_id, row.status) == (call.pk, "Refusé")
