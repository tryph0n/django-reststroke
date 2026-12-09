"""The kind of work of a call, fixed at its arrival (#448)."""

import pytest
from django.db.models import ProtectedError
from rules import propose_and_activate, rule_in_force, two_authors, waiting_rule
from tools import arrive, ready, search_tool

from reststroke.models import Call, KindOfWork, Rule
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


@pytest.fixture
def pay():
    return KindOfWork.objects.create(name="Pay")


@pytest.fixture
def fetch():
    return KindOfWork.objects.create(name="Fetch data")


@pytest.fixture
def tool():
    tool = search_tool()
    ready(tool)
    return tool


def test_a_call_takes_the_kind_of_the_version_that_it_cites_not_the_kind_of_its_tool(
    tool, pay, fetch
):
    tool.kind = fetch
    tool.save()
    rule_in_force(tool, Rule.Effect.ACCEPT, kind=pay)

    call = arrive()

    assert call.status == CallStatus.ACCEPTED
    assert call.kind == pay


@pytest.mark.parametrize(
    ("effect", "status"),
    [
        (Rule.Effect.ACCEPT, CallStatus.ACCEPTED),
        (Rule.Effect.REFUSE, CallStatus.REFUSED),
        (Rule.Effect.ASK, CallStatus.PENDING),
    ],
)
def test_a_call_gets_the_kind_of_its_tool_when_the_cited_rule_has_none_or_no_rule_is_cited(
    tool, fetch, effect, status
):
    tool.kind = fetch
    tool.save()
    assert arrive().kind == fetch
    rule_in_force(tool, effect)

    call = arrive()

    assert call.status == status
    assert call.kind == fetch


def test_a_call_has_no_kind_when_neither_the_cited_version_nor_the_tool_has_one(tool):
    rule_in_force(tool, Rule.Effect.ACCEPT)

    assert arrive().kind is None


def test_a_rule_in_observation_and_a_waiting_text_give_no_kind(tool, pay, fetch):
    tool.kind = fetch
    tool.save()
    rule_in_force(tool, Rule.Effect.REFUSE, mode=Rule.Mode.OBSERVATION, kind=pay)
    waiting_rule(tool, kind=pay)

    call = arrive()

    assert call.status == CallStatus.PENDING
    assert call.kind == fetch


def test_the_kind_of_a_stored_call_stays_when_the_tool_and_the_rule_change(
    tool, pay, fetch
):
    rule = rule_in_force(tool, Rule.Effect.ACCEPT, kind=pay)
    call = arrive()

    tool.kind = fetch
    tool.save()
    propose_and_activate(rule, two_authors(), Rule.Effect.ACCEPT, kind=fetch)

    rule.refresh_from_db()
    assert rule.in_force.number == 2
    assert rule.in_force.kind == fetch
    assert Call.objects.get(pk=call.pk).kind == pay


def test_two_calls_that_differ_only_in_their_kind_have_the_same_fingerprint(
    tool, pay, fetch
):
    call = arrive()
    plain = call.compute_fingerprint()

    call.kind = pay
    assert call.compute_fingerprint() == plain
    call.kind = fetch
    assert call.compute_fingerprint() == plain


def test_a_kind_that_a_call_has_cannot_be_deleted(tool, pay):
    tool.kind = pay
    tool.save()
    arrive()
    tool.kind = None
    tool.save()

    with pytest.raises(ProtectedError):
        pay.delete()
