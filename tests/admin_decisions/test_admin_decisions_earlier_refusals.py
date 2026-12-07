import pytest
from admin_decisions_helpers import (
    BODY,
    arrive,
    client_of,
    last_entry,
    origins,
    refuse_url,
)
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import formats, timezone
from gate_keys import gate_client
from rules import rule_in_force
from tools import reviewed_tool

from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision, DecisionRight, Rule, Tool
from reststroke.pages.decision_view import build_decision_view
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


def arrival(known, **changes):
    response = gate_client().post(
        reverse("reststroke:arrival"),
        {**BODY, "origin_reference": f"origin-{next(origins)}", **changes},
        content_type="application/json",
    )
    assert response.status_code == 201
    return Call.objects.get(pk=response.json()["call"])


def refuse_by_person(known, decider, **changes):
    refused = arrive(known, **changes)
    decide(
        refused,
        decider,
        Decision.Outcome.REFUSED,
        "reason-of-a-person",
        fingerprint=refused.fingerprint,
    )
    return refused, "reason-of-a-person"


def refuse_by_rule(known, decider, **changes):
    rule = rule_in_force(Tool.objects.get(), Rule.Effect.REFUSE)
    refused = arrival(known, **changes)
    rule.delete()
    return refused, "refused_by_rule"


def refuse_at_entry(known, decider, **changes):
    get_user_model().objects.filter(pk=known.pk).update(is_active=False)
    refused = arrival(known, **changes)
    get_user_model().objects.filter(pk=known.pk).update(is_active=True)
    return refused, "not_allowed"


REFUSALS = {
    "person": refuse_by_person,
    "rule": refuse_by_rule,
    "entry": refuse_at_entry,
}


def refusal_time(call):
    decision = call.decisions.last()
    return decision.decided_at if decision else last_entry(call).created_at


@pytest.mark.parametrize("kind", REFUSALS)
def test_a_new_call_shows_the_earlier_refusal_as_the_agent_got_it(kind, known, decider):
    refused, reason = REFUSALS[kind](known, decider)
    gate_answer = gate_client().get(reverse("reststroke:answer", args=[refused.pk]))
    assert gate_answer.json()["reason"] == reason

    page = client_of(decider).get(refuse_url(arrive(known))).content.decode()

    assert "Refus précédents de cet outil dans cette session" in page
    assert f"<td>{reason}</td>" in page
    moment = formats.date_format(
        timezone.localtime(refusal_time(refused)), "DATETIME_FORMAT"
    )
    assert f"<td>{moment}</td>" in page


def test_the_reason_of_a_person_shows_its_hidden_characters(known, decider):
    refused = arrive(known)
    decide(
        refused,
        decider,
        Decision.Outcome.REFUSED,
        "a\u202eb\x01c",
        fingerprint=refused.fingerprint,
    )

    page = client_of(decider).get(refuse_url(arrive(known))).content.decode()

    assert "<td>a\\u202eb\\u0001c</td>" in page
    assert not {"\u202e", "\x01"} & set(page)


def test_two_earlier_refusals_show_newest_first(known, decider):
    for reason in ("reason-first", "reason-second"):
        refused = arrive(known)
        decide(
            refused,
            decider,
            Decision.Outcome.REFUSED,
            reason,
            fingerprint=refused.fingerprint,
        )

    page = client_of(decider).get(refuse_url(arrive(known))).content.decode()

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
    expired = arrive(known)
    Call.objects.filter(pk=expired.pk).update(status=CallStatus.EXPIRED)


def earlier_accepted(known, decider):
    accepted = arrive(known)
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

    page = client_of(decider).get(refuse_url(arrive(known))).content.decode()

    assert "Refus précédents" not in page
    assert "reason-of-a-person" not in page


def test_a_refusal_that_arrived_after_the_call_is_not_shown(known, decider):
    viewed = arrive(known)
    refuse_by_person(known, decider)

    page = client_of(decider).get(refuse_url(viewed)).content.decode()

    assert "Refus précédents" not in page


def test_two_calls_with_the_same_time_count_by_their_pk(known, decider):
    first, _ = refuse_by_person(known, decider)
    second, _ = refuse_by_person(known, decider)
    Call.objects.filter(pk=second.pk).update(created_at=first.created_at)
    second.refresh_from_db()

    assert len(build_decision_view(second).earlier_refusals) == 1
    assert build_decision_view(first).earlier_refusals == []


def test_the_view_makes_no_query_per_earlier_refusal(known, decider):
    refuse_by_person(known, decider)
    viewed = arrive(known)
    with CaptureQueriesContext(connection) as one:
        build_decision_view(viewed)
    for _ in range(3):
        refuse_by_person(known, decider)
    viewed = arrive(known)
    with CaptureQueriesContext(connection) as four:
        assert len(build_decision_view(viewed).earlier_refusals) == 4

    assert len(four) == len(one)
