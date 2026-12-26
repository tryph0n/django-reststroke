import pytest
from django.urls import reverse
from inbox_calls import (
    accepted_not_forwarded,
    forwarded_by_the_reader,
    refused_before_the_forward,
)
from inbox_helpers import url
from requesters import make_known
from tools import client_of, person, search_tool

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


def forwarded_with(outcome, known, tool, decider):
    call = forwarded_by_the_reader(known, tool, decider)
    Call.objects.filter(pk=call.pk).update(outcome=outcome)
    return call


@pytest.mark.parametrize(("outcome", "text"), CASES)
def test_a_forwarded_call_has_its_outcome_after_its_status(outcome, text):
    assert status_text(Call(status=CallStatus.FORWARDED, outcome=outcome)) == text


def test_an_accepted_call_that_was_not_forwarded_has_no_outcome_in_its_status():
    assert status_text(Call(status=CallStatus.ACCEPTED)) == "Accepté"


@pytest.mark.parametrize(
    ("outcome", "wording", "advice", "green"),
    [
        ("succeeded", "Réussi", False, True),
        ("failed", "Échoué", False, False),
        ("unknown", "Inconnu (l’appel a pu s’exécuter ou non)", True, False),
    ],
)
def test_the_page_of_a_forwarded_call_tells_the_outcome_and_keeps_the_stamp(
    known, tool, decider, outcome, wording, advice, green
):
    call = forwarded_with(outcome, known, tool, decider)

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert f"Résultat de l’appel\u00a0: {wording}." in page
    assert 'reststroke-stamp reststroke-stamp-accepted">Accepté</p>' in page
    assert ("Vérifiez dans l’outil" in page) is advice
    assert ("reststroke-status-succeeded" in page) is green


def test_the_page_of_an_accepted_call_that_was_not_forwarded_shows_no_outcome(
    known, tool, decider
):
    call = accepted_not_forwarded(known, tool, decider)

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert "Résultat de l’appel" not in page


@pytest.mark.parametrize(
    ("page_name", "reader"), [("decided", "decider"), ("mine", "known")]
)
def test_the_lists_of_a_person_give_the_status_with_its_outcome(
    known, tool, decider, page_name, reader
):
    forwarded_with("failed", known, tool, decider)
    person_who_reads = {"decider": decider, "known": known}[reader]

    page = client_of(person_who_reads).get(reverse(f"reststroke_inbox:{page_name}"))

    assert "Transmis · Échoué" in page.content.decode()


def test_the_history_of_a_tool_gives_the_status_with_its_outcome(known, tool, decider):
    call = forwarded_with("failed", known, tool, decider)

    page = client_of(decider).get(
        reverse("reststroke_inbox:tool_history", args=[call.tool_id])
    )

    assert "Transmis · Échoué" in page.content.decode()


def test_decided_calls_gives_the_status_of_a_call_refused_after_its_acceptance(
    known, tool, decider
):
    call = refused_before_the_forward(known, tool, decider)

    [row] = client_of(decider).get(reverse("reststroke_inbox:decided")).context["rows"]

    assert (row.decision.call_id, row.status) == (call.pk, "Refusé")
