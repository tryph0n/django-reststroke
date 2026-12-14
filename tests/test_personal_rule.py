import pytest
from arrival_requests import arrival_answer
from django.core.exceptions import ValidationError
from requesters import make_known, make_requester
from rules import activate, waiting_author
from tools import search_tool, superuser

from reststroke.models import Call, Rule, RuleRight
from reststroke.rules.activations import AUTHOR_CANNOT_ACTIVATE, ActivationRefused
from reststroke.rules.personal import make_personal_rule

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def requester(tool):
    return make_known(tool)


def arrive(gate, requester="requester"):
    return arrival_answer(gate, requester=requester, origin_reference=requester)


def test_the_personal_rule_waits_for_a_person_other_than_its_author(requester, tool):
    RuleRight.objects.create(tool=tool, group=requester.groups.get())
    rule = make_personal_rule(requester, tool)

    assert (rule.person, rule.in_force) == (requester, None)
    assert waiting_author(rule) == requester
    waiting = rule.waiting
    assert (waiting.effect, waiting.argument, waiting.daily_budget) == (
        "accept",
        "",
        None,
    )
    with pytest.raises(ActivationRefused) as refused:
        activate(rule, requester)
    assert refused.value.reason_code == AUTHOR_CANNOT_ACTIVATE


def test_a_call_of_the_person_waits_until_the_rule_is_activated(gate, requester, tool):
    make_personal_rule(requester, tool)

    answer = arrive(gate)

    assert answer["answer"] == "pending"
    assert Call.objects.get().audit_entries.get().rule == ""


def test_an_activated_personal_rule_accepts_the_calls_of_its_person_only(
    gate, requester, tool
):
    make_requester(tool, "other")
    rule = make_personal_rule(requester, tool)
    activate(rule, superuser("second"))

    mine = arrive(gate)
    other = arrive(gate, "other")

    assert (mine["answer"], other["answer"]) == ("yes", "pending")
    entry = Call.objects.get(pk=mine["call"]).audit_entries.get()
    assert (entry.rule, entry.rule_version) == (str(rule.pk), 1)


def test_the_mark_sends_data_out_set_later_makes_a_call_of_the_person_wait(
    gate, requester, tool
):
    rule = make_personal_rule(requester, tool)
    activate(rule, superuser("second"))
    tool.sends_data_out = True
    tool.save()

    answer = arrive(gate)

    assert answer["answer"] == "pending"
    entry = Call.objects.get(pk=answer["call"]).audit_entries.get()
    assert (entry.rule, entry.reason_code) == (str(rule.pk), "sends_data_out")


def test_the_function_refuses_a_tool_marked_sends_data_out(requester, tool):
    tool.sends_data_out = True
    tool.save()

    with pytest.raises(ValidationError):
        make_personal_rule(requester, tool)

    assert not Rule.objects.exists()


def test_two_calls_for_the_same_person_and_tool_give_one_rule(requester, tool):
    first = make_personal_rule(requester, tool)
    second = make_personal_rule(requester, tool)
    activate(first, superuser("second"))
    third = make_personal_rule(requester, tool)

    assert first == second == third
    assert Rule.objects.count() == 1
