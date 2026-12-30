import pytest
from admin_decisions_helpers import refuse_url, set_entries
from django.utils.html import escape

from reststroke.calls.decisions import FINGERPRINT_MISMATCH
from reststroke.rights import NO_RIGHT_TO_DECIDE
from reststroke.rules.evaluation import (
    AGENT_WITHOUT_RIGHT,
    DAILY_BUDGET_USED_UP,
    RULE_EVALUATION_FAILED,
    SENDS_DATA_OUT,
    TOOL_TO_REVIEW,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


WHY_HEADING = "Pourquoi l’appel attend"


WHY_ASKED = "La règle 48213 demande qu’une personne décide."


WHY_FAILED = (
    "La règle 48213 n’a pas pu comparer son argument\u00a0: une personne décide."
)


WHY_DATA_OUT = (
    "La règle 48213 accepte cet appel, mais son outil peut envoyer des données "
    "à l’extérieur\u00a0: une personne décide."
)


WHY_BUDGET = (
    "La règle 48213 accepte cet appel, mais son budget du jour est épuisé\u00a0: "
    "une personne décide."
)


WHY_TO_REVIEW = (
    "La règle 48213 accepte cet appel, mais personne n’a relu la définition "
    "actuelle de son outil\u00a0: une personne décide."
)


WHY_AGENT = (
    "La règle 48213 accepte cet appel, mais l’agent n’a pas le droit d’utiliser "
    "cet outil\u00a0: une personne décide."
)


WHY_NO_RULE = "Aucune règle ne décide cet appel\u00a0: une personne décide."


WHY_CHANGED = "L’appel a changé après son acceptation\u00a0: il attend de nouveau."


@pytest.mark.parametrize(
    ("rule", "code", "text"),
    [
        ("", "", WHY_NO_RULE),
        ("48213", "", WHY_ASKED),
        ("48213", RULE_EVALUATION_FAILED, WHY_FAILED),
        ("48213", SENDS_DATA_OUT, WHY_DATA_OUT),
        ("48213", DAILY_BUDGET_USED_UP, WHY_BUDGET),
        ("48213", TOOL_TO_REVIEW, WHY_TO_REVIEW),
        ("48213", AGENT_WITHOUT_RIGHT, WHY_AGENT),
        ("", FINGERPRINT_MISMATCH, WHY_CHANGED),
        ("", "other_code", "other_code"),
    ],
)
def test_the_page_says_why_the_call_waits(call, admin_client, rule, code, text):
    set_entries(call, ("", CallStatus.PENDING, rule, code))
    content = admin_client.get(refuse_url(call)).content.decode()
    assert WHY_HEADING in content
    assert escape(text) in content


def test_the_reason_comes_from_the_last_entry_that_made_the_call_wait(
    call, admin_client
):
    set_entries(
        call,
        ("", CallStatus.PENDING, "48213", DAILY_BUDGET_USED_UP),
        (CallStatus.PENDING, CallStatus.ACCEPTED, "", ""),
        (CallStatus.ACCEPTED, CallStatus.PENDING, "", FINGERPRINT_MISMATCH),
        (CallStatus.PENDING, CallStatus.PENDING, "", NO_RIGHT_TO_DECIDE),
    )
    content = admin_client.get(refuse_url(call)).content.decode()
    assert escape(WHY_CHANGED) in content
    assert NO_RIGHT_TO_DECIDE not in content
    assert escape(WHY_BUDGET) not in content


def test_a_call_with_no_such_entry_shows_no_reason(call, admin_client):
    set_entries(call)
    response = admin_client.get(refuse_url(call))
    assert response.status_code == 200
    assert WHY_HEADING not in response.content.decode()
