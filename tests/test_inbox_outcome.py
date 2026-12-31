import re

import pytest
from django.urls import reverse
from inbox_calls import (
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
    ("outcome", "line", "panel", "advice", "green"),
    [
        ("succeeded", "Accepté, l’outil a réussi", "Terminé", False, True),
        (
            *("failed", "Accepté, l’outil a échoué", "L’appel s’est arrêté ici"),
            *(True, False),
        ),
        (
            *("unknown", "Accepté, résultat inconnu", "Dernière étape connue"),
            *(True, False),
        ),
        ("", "Accepté, résultat attendu", "L’appel est ici", False, False),
    ],
)
def test_the_page_of_a_gone_call_says_what_the_tool_reported_and_where_the_call_is(
    known, tool, decider, outcome, line, panel, advice, green
):
    call = forwarded_with(outcome, known, tool, decider)

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert f"<strong>{line}</strong>" in page
    assert re.findall(r'<p class="reststroke-pin"><span>(.*?)</span>', page) == [panel]
    assert ("Vérifiez dans l’outil" in page) is advice
    assert ("reststroke-status-succeeded" in page) is green


@pytest.mark.parametrize(
    ("page_name", "reader"), [("decided", "decider"), ("mine", "known")]
)
def test_the_lists_of_a_person_give_the_status_with_its_outcome(
    known, tool, decider, page_name, reader
):
    forwarded_with("failed", known, tool, decider)
    person_who_reads = {"decider": decider, "known": known}[reader]

    page = client_of(person_who_reads).get(
        reverse("reststroke_inbox:follow_up_view", args=[page_name])
    )

    assert "Transmis · Échoué" in page.content.decode()


def test_the_history_of_a_tool_gives_the_status_with_its_outcome(known, tool, decider):
    call = forwarded_with("failed", known, tool, decider)

    page = client_of(decider).get(
        reverse("reststroke_inbox:follow_up_tool", args=[call.tool_id])
    )

    assert "Transmis · Échoué" in page.content.decode()


def test_decided_calls_gives_the_status_of_a_call_refused_after_its_acceptance(
    known, tool, decider
):
    call = refused_before_the_forward(known, tool, decider)

    [row] = (
        client_of(decider)
        .get(reverse("reststroke_inbox:follow_up_view", args=["decided"]))
        .context["rows"]
    )

    assert (row.call_id, row.status) == (call.pk, "Refusé")
