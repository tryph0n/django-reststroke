import pytest
from admin_decisions_helpers import (
    arrive,
    last_entry,
    refuse_url,
)
from arrival_requests import get_answer
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import formats, timezone
from inbox_calls import refused_with_no_entry_left
from rules import rule_in_force
from tools import client_of, person, reviewed_tool

from reststroke.calls.decisions import decide
from reststroke.models import Agent, Call, Decision, DecisionRight, Rule, Tool
from reststroke.pages.decision_view import build_decision_view
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


def refuse_by_person(known, decider, **changes):
    refused = arrive(**changes)
    decide(
        refused,
        decider,
        Decision.Outcome.REFUSED,
        "reason-of-a-person",
        fingerprint=refused.fingerprint,
        reason_code="other",
    )
    return refused, "other"


def refuse_by_rule(known, decider, **changes):
    rule = rule_in_force(Tool.objects.get(), Rule.Effect.REFUSE)
    refused = arrive(answer="no", **changes)
    rule.delete()
    return refused, "refused_by_rule"


def refuse_at_entry(known, decider, **changes):
    get_user_model().objects.filter(pk=known.pk).update(is_active=False)
    refused = arrive(answer="no", **changes)
    get_user_model().objects.filter(pk=known.pk).update(is_active=True)
    return refused, "inactive_requester"


def refuse_outside_the_list(known, decider, **changes):
    """Refuse at entry the call of another requester, whom the list does not name."""
    other = person("other")
    Agent.requesters.through.objects.filter(user=other).delete()
    return arrive(answer="no", requester="other", **changes), "not_allowed"


REFUSALS = {
    "person": refuse_by_person,
    "rule": refuse_by_rule,
    "entry": refuse_at_entry,
    "outside-the-list": refuse_outside_the_list,
}
# What the page shows for the code that the gate got: its label, and for a
# refusal by a person the details.
SHOWN = {
    "person": "Autre<br>reason-of-a-person",
    "rule": "Refusé par une règle",
    "entry": "Le demandeur est un utilisateur inactif",
    "outside-the-list": "Non permis, voir l’audit",
}


def refusal_time(call):
    decision = call.decisions.last()
    return decision.decided_at if decision else last_entry(call).created_at


@pytest.mark.parametrize("kind", REFUSALS)
def test_a_new_call_shows_the_earlier_refusal_with_the_reason_that_the_agent_got(
    kind, known, decider
):
    refused, reason = REFUSALS[kind](known, decider)
    gate_answer = get_answer(refused.pk)
    assert gate_answer.json()["reason"] == reason

    page = client_of(decider).get(refuse_url(arrive())).content.decode()

    assert "Refus précédents de cet outil dans cette session" in page
    assert f"<td>{SHOWN[kind]}</td>" in page
    moment = formats.date_format(
        timezone.localtime(refusal_time(refused)), "DATETIME_FORMAT"
    )
    assert f"<td>{moment}</td>" in page


def test_an_earlier_refusal_with_no_audit_entry_left_is_not_listed(known, decider):
    refused_with_no_entry_left(known, None, decider)
    Agent.objects.get().requesters.add(known)

    page = client_of(decider).get(refuse_url(arrive()))

    assert page.status_code == 200
    assert "Refus précédents de cet outil" not in page.content.decode()


def test_the_details_of_a_person_that_equal_a_code_show_as_typed(known, decider):
    refused = arrive()
    decide(
        refused,
        decider,
        Decision.Outcome.REFUSED,
        "inactive_requester",
        fingerprint=refused.fingerprint,
        reason_code="other",
    )

    page = client_of(decider).get(refuse_url(arrive())).content.decode()

    assert "<td>Autre<br>inactive_requester</td>" in page


def test_the_details_of_a_person_show_their_hidden_characters(known, decider):
    refused = arrive()
    decide(
        refused,
        decider,
        Decision.Outcome.REFUSED,
        "a\u202eb\x01c",
        fingerprint=refused.fingerprint,
        reason_code="other",
    )

    page = client_of(decider).get(refuse_url(arrive())).content.decode()

    assert "<td>Autre<br>a\\u202eb\\u0001c</td>" in page
    assert not {"\u202e", "\x01"} & set(page)


def test_two_earlier_refusals_show_newest_first(known, decider):
    for reason in ("reason-first", "reason-second"):
        refused = arrive()
        decide(
            refused,
            decider,
            Decision.Outcome.REFUSED,
            reason,
            fingerprint=refused.fingerprint,
            reason_code="other",
        )

    page = client_of(decider).get(refuse_url(arrive())).content.decode()

    assert page.index("reason-second") < page.index("reason-first")


def earlier_other_session(known, decider):
    return refuse_by_person(known, decider, session_reference="session-2")


def earlier_other_tool(known, decider):
    other = reviewed_tool(
        server="docs", name="other", sends_data_out=False, arguments=OPEN
    )
    DecisionRight.objects.create(tool=other, group=Group.objects.get())
    return refuse_by_person(known, decider, tool="other")


def earlier_expired(known, decider):
    expired = arrive()
    Call.objects.filter(pk=expired.pk).update(status=CallStatus.EXPIRED)


def earlier_accepted(known, decider):
    accepted = arrive()
    decide(
        accepted,
        decider,
        Decision.Outcome.ACCEPTED,
        fingerprint=accepted.fingerprint,
    )


@pytest.mark.parametrize(
    "earlier",
    [earlier_other_session, earlier_other_tool, earlier_expired, earlier_accepted],
)
def test_other_calls_are_not_earlier_refusals(earlier, known, decider):
    earlier(known, decider)

    page = client_of(decider).get(refuse_url(arrive())).content.decode()

    assert "Refus précédents" not in page
    assert "reason-of-a-person" not in page


def test_a_refusal_that_arrived_after_the_call_is_not_shown(known, decider):
    viewed = arrive()
    refuse_by_person(known, decider)

    page = client_of(decider).get(refuse_url(viewed)).content.decode()

    assert "Refus précédents" not in page


def test_two_calls_with_the_same_time_count_by_their_pk(known, decider):
    first, _ = refuse_by_person(known, decider)
    second, _ = refuse_by_person(known, decider)
    Call.objects.filter(pk=second.pk).update(created_at=first.created_at)
    second.refresh_from_db()

    assert len(build_decision_view(second, decider).earlier_refusals) == 1
    assert build_decision_view(first, decider).earlier_refusals == []


def test_the_view_makes_no_query_per_earlier_refusal(known, decider):
    refuse_by_person(known, decider)
    refuse_at_entry(known, decider)
    build_decision_view(arrive(), decider)
    viewed = arrive()
    with CaptureQueriesContext(connection) as one:
        build_decision_view(viewed, decider)
    queries_with_one_step = len(one)
    for _ in range(3):
        refuse_by_person(known, decider)
        refuse_at_entry(known, decider)
    viewed = arrive()
    with CaptureQueriesContext(connection) as four:
        assert len(build_decision_view(viewed, decider).earlier_refusals) == 8

    assert len(four) == queries_with_one_step


def test_a_staff_reader_with_view_call_sees_the_refusal_of_a_call_whose_tool_was_removed(
    known, tool, decider
):
    refused, _ = refuse_by_person(known, decider)
    Tool.objects.filter(pk=tool.pk).delete()
    new_tool = reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )
    DecisionRight.objects.create(tool=new_tool, group=Group.objects.get())

    page = client_of(decider).get(refuse_url(arrive())).content.decode()

    assert "Refus précédents de cet outil dans cette session" in page
    assert f"<td>{SHOWN['person']}</td>" in page
    moment = formats.date_format(
        timezone.localtime(refusal_time(refused)), "DATETIME_FORMAT"
    )
    assert f"<td>{moment}</td>" in page
