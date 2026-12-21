"""An "ask" rule that needs more approvals than its tool (#674)."""

import pytest
from django.urls import reverse
from inbox_calls import accepted_by
from inbox_helpers import arrive, url
from requesters import make_known
from rules import propose_and_activate, rule_in_force, two_authors
from tools import allow_decisions, client_of, person, search_tool, superuser

from reststroke.calls.decisions import ALREADY_APPROVED, DecisionRefused
from reststroke.models import Call, Rule, Tool
from reststroke.pages.inbox import decidable_calls
from reststroke.rules.in_force import requirements_now
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ASK = Rule.Effect.ASK


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def requester(tool):
    user = make_known(tool)
    allow_decisions(user, tool)
    return user


def status_after_acceptance_by(user, call):
    accepted_by(call, user)
    return Call.objects.get(pk=call.pk).status


def lower_to_one(rule):
    propose_and_activate(rule, two_authors(), ASK, approvals_needed=1)


@pytest.mark.parametrize(
    ("of_the_tool", "stored", "lines"),
    [
        pytest.param(
            1,
            (2, "77", 1),
            ["Approvals: 0 of 2", "Number set by: rule 77, version 1"],
            id="rule-above-the-tool",
        ),
        pytest.param(
            3,
            (3, "", None),
            ["Approvals: 0 of 3", "Number set by: the tool"],
            id="tool-above-the-rule",
        ),
    ],
)
def test_a_call_stores_the_larger_number_and_the_inbox_shows_it_with_its_source(
    tool, requester, of_the_tool, stored, lines
):
    Tool.objects.filter(pk=tool.pk).update(approvals_needed=of_the_tool)
    rule_in_force(tool, ASK, pk=77, approvals_needed=2)

    call = arrive()

    page = client_of(requester).get(url("decision", call)).content.decode()
    assert (
        call.approvals_needed,
        call.approvals_rule,
        call.approvals_rule_version,
    ) == stored
    assert [line for line in lines if f"<p>{line}</p>" in page] == lines


def test_the_admin_page_of_a_call_shows_the_rule_that_needs_several_approvals(
    tool, requester
):
    rule_in_force(tool, ASK, pk=77, approvals_needed=2)
    address = reverse("admin:reststroke_call_change", args=[arrive().pk])

    page = client_of(superuser("reader")).get(address).content.decode()

    assert "<p>Approvals: 0 of 2</p>" in page
    assert "<p>Number set by: rule 77, version 1</p>" in page


def test_a_rule_activated_while_a_call_waits_makes_it_need_two_persons(tool, requester):
    call = arrive()
    rule_in_force(tool, ASK, approvals_needed=2)

    assert status_after_acceptance_by(requester, call) == CallStatus.PENDING
    other = person("other", tool)
    assert status_after_acceptance_by(other, call) == CallStatus.ACCEPTED


def test_a_lowered_rule_gives_back_the_number_of_a_call_but_not_below_its_arrival(
    tool, requester
):
    before_the_rule = arrive()
    rule = rule_in_force(tool, ASK, approvals_needed=2)
    under_the_rule = arrive()
    two = (0, None, 2, (str(rule.pk), 1))
    assert requirements_now(before_the_rule) == two

    lower_to_one(rule)

    assert requirements_now(before_the_rule) == (0, None, 1, None)
    assert requirements_now(under_the_rule) == two


def test_a_call_with_one_acceptance_still_needs_another_person_after_the_rule_is_lowered(
    tool, requester
):
    call = arrive()
    rule = rule_in_force(tool, ASK, approvals_needed=2)
    accepted_by(call, requester)
    lower_to_one(rule)
    other = person("other", tool)

    assert (decidable_calls(requester), decidable_calls(other)) == ([], [call])
    with pytest.raises(DecisionRefused) as refused:
        accepted_by(call, requester)
    assert refused.value.reason_code == ALREADY_APPROVED
    assert status_after_acceptance_by(other, call) == CallStatus.ACCEPTED
