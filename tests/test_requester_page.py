"""The page of a call for its requester, who may not decide it, and its state answer.

A leak is the risk here, so each thing that the page must not show has a text of its
own, and the page of a person who decides must show that same text.
"""

import re
from datetime import UTC, datetime, timedelta

import pytest
from arrival_requests import change_arguments
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone
from inbox_calls import (
    accepted_by,
    accepted_not_forwarded,
    expired_after_an_acceptance,
    forwarded_by_the_reader,
    refused_at_arrival,
    refused_before_the_forward,
    refused_by_another_person,
)
from inbox_helpers import arrive, url
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, client_of, person, search_tool

from reststroke.calls.decisions import decide
from reststroke.calls.outcomes import report_outcome
from reststroke.content_emptying import empty_content
from reststroke.models import Agent, Call, Decision, Rule, Tool
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ARGUMENT = "arguments-7f3a"
NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
NO_CHANGE = {"notice": "", "label": "", "short": "", "content_changed": False}


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def page_of(user, call):
    response = client_of(user).get(url("decision", call))
    assert response.status_code == 200
    return response


def text_of(user, call):
    return page_of(user, call).content.decode()


def state_url_of(user, call):
    return page_of(user, call).context["state_url"]


def waiting(known, tool, decider):
    return arrive()


def reported(outcome):
    def build(known, tool, decider):
        call = forwarded_by_the_reader(known, tool, decider)
        report_outcome(call.pk, outcome)
        return call

    build.__name__ = outcome
    return build


@pytest.mark.parametrize(
    ("build", "said"),
    [
        (waiting, ["A person decides", "step 3 of 5: a person decides"]),
        (accepted_not_forwarded, ["Accepted, not gone out yet", "by decider, "]),
        (
            forwarded_by_the_reader,
            ["Accepted, waiting for the result", "by decider, ", "Gone to the tool"],
        ),
        (reported("succeeded"), ["Accepted, the tool succeeded", "Succeeded"]),
        (reported("failed"), ["Accepted, the tool failed", "Failed"]),
        (
            reported("unknown"),
            [
                "Accepted, unknown result",
                "Check in the tool before you ask the agent for this call again.",
            ],
        ),
        (
            refused_by_another_person,
            [
                "Refused, nothing went out",
                "by other, ",
                "Other\nToo late",
                "Refused by mistake? Ask the agent to make the call again.",
            ],
        ),
        (refused_at_arrival, ["Refused, nothing went out", "by reststroke, on arriv"]),
        (
            refused_before_the_forward,
            ["Accepted, never went out", "Refused by reststroke, "],
        ),
        (expired_after_an_acceptance, ["Expired, nothing went out", "Not accepted"]),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_the_requester_reads_the_content_the_decision_and_the_result_of_each_call(
    known, tool, decider, build, said
):
    call = build(known, tool, decider)
    Call.objects.filter(pk=call.pk).update(requester_message="message-4c1d")
    [value] = Call.objects.get(pk=call.pk).arguments.values()

    page = text_of(known, call)

    assert [text for text in ("message-4c1d", value, *said) if text not in page] == []
    assert "<form" not in page.split("<main")[1]


def test_an_emptied_call_says_so_and_keeps_its_decision(known, tool, decider):
    call = refused_by_another_person(known, tool, decider)
    empty_content(0, now=timezone.now() + timedelta(days=2))

    page = text_of(known, call)

    assert "Content emptied on " in page
    assert "by other, " in page
    assert ARGUMENT not in page
    assert "No argument." not in page


@pytest.mark.parametrize(
    ("language", "start", "end"),
    [
        ("en", "Content emptied on", "p.m.</p>"),
        ("fr", "Contenu vidé le", "2027 16:30.</p>"),
    ],
)
def test_the_emptied_date_ends_with_one_full_stop(
    known, tool, decider, settings, language, start, end
):
    settings.LANGUAGE_CODE = language
    call = refused_by_another_person(known, tool, decider)
    empty_content(0, now=datetime(2027, 1, 5, 15, 30, tzinfo=UTC))

    page = text_of(known, call)

    sentence = re.search(rf"{start} [^<]*</p>", page).group()
    assert sentence.endswith(end)
    assert ".." not in sentence


def test_the_call_of_another_person_is_not_found_nor_is_its_state(known):
    call = arrive()
    client = client_of(person("viewer"))
    missing = Call(pk=call.pk + 1000)

    for name in ("decision", "state"):
        response = client.get(url(name, call))
        assert response.status_code == 404
        assert response.content == client.get(url(name, missing)).content


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize(
    ("name", "sent"),
    [
        ("accept", {}),
        ("accept", {"check_copy": "1", "copied_value": ARGUMENT}),
        ("refuse", {"reason": "not_requested"}),
        ("stop_agent", {}),
    ],
    ids=["accept", "check of the copy", "refuse", "stop the agent"],
)
def test_each_address_that_decides_or_stops_is_not_found_for_the_requester(
    known, name, sent, method
):
    call = arrive()
    data = {"fingerprint": call.compute_fingerprint(), **sent}

    response = getattr(client_of(known), method)(url(name, call), data)

    assert response.status_code == 404
    call.refresh_from_db()
    assert (call.status, call.agent.is_active) == (CallStatus.PENDING, True)
    assert not Decision.objects.exists()


# What the page to decide shows, and the page of the requester must not.
HIDDEN = {
    "reason of the wait, and rule": "4321",
    "approvals": "Approvals",
    "person who approved": "approver-9d2e",
    "group that may decide": "reader-group",
    "sensitivity level": "sensitivity level",
    "mark of the tool": "May send data out",
    "mark of the rights": "Above the rights of the requester",
    "mark of the tool list": "Outside the tool list of the agent",
    "tool list": "Tool list of the agent",
    "purpose of the agent": "purpose-6b1c",
    "help to decide": "check-2f8a",
    "session": "session-7e5d",
    "other call of the session, and its refusal": "earlier-1c2d",
    "justification": "justification-3a9b",
    "quoted text": "evidence-5a7f",
    "facts noted by reststroke": "Noted by reststroke",
    "precedent of the value": "is compared with nothing",
    "field of the copy": "To accept, copy",
}


@pytest.fixture
def reader(tool):
    user = person("reader")
    allow_decisions(user, tool, level=3)
    return user


@pytest.fixture
def approver(tool):
    user = person("approver-9d2e")
    allow_decisions(user, tool, level=3)
    return user


@pytest.fixture
def guarded_call(tool, known, reader):
    """A call of level 3 that a rule keeps for two approvals, with all that is hidden."""
    Tool.objects.filter(pk=tool.pk).update(
        sends_data_out=True, main_argument="query", what_to_check="check-2f8a"
    )
    Agent.objects.update(purpose="purpose-6b1c")
    Agent.objects.get().tool_rights.all().delete()
    rule_in_force(tool, Rule.Effect.ASK, pk=4321, level=3, approvals_needed=2)
    earlier = arrive(session_reference="session-7e5d")
    decide(
        earlier,
        reader,
        Decision.Outcome.REFUSED,
        "earlier-1c2d",
        fingerprint=earlier.compute_fingerprint(),
        reason_code="other",
    )
    return arrive(
        session_reference="session-7e5d",
        requester_message="message-4c1d",
        justification="justification-3a9b",
        evidence="evidence-5a7f",
    )


def test_a_call_above_every_level_opens_with_nothing_that_helps_to_pass(
    known, reader, approver, guarded_call
):
    accepted_by(guarded_call, approver)

    requester_page = text_of(known, guarded_call)
    page_to_decide = text_of(reader, guarded_call)

    assert "message-4c1d" in requester_page
    assert ARGUMENT in requester_page
    assert [k for k, text in HIDDEN.items() if text not in page_to_decide] == []
    assert [k for k, text in HIDDEN.items() if text in requester_page] == []


def test_the_state_of_a_call_above_every_level_tells_nothing_of_its_approvals(
    known, approver, guarded_call
):
    client = client_of(known)
    state_url = state_url_of(known, guarded_call)
    accepted_by(guarded_call, approver)

    state = client.get(state_url).json()

    assert state == {
        "status": "pending",
        "decisions": [],
        **NO_CHANGE,
        "closed": False,
        "final": False,
    }


def test_the_state_url_does_not_change_with_what_the_page_does_not_show(
    known, approver, guarded_call
):
    before = state_url_of(known, guarded_call)
    accepted_by(guarded_call, approver)
    Call.objects.filter(pk=guarded_call.pk).update(
        justification="another reason", evidence="another text"
    )

    assert state_url_of(known, guarded_call) == before


@pytest.mark.parametrize(
    ("effect", "answer", "verb"),
    [(Rule.Effect.ACCEPT, "yes", "accepted"), (Rule.Effect.REFUSE, "no", "refused")],
)
def test_a_rule_that_decided_is_a_rule_with_no_number_and_no_version(
    known, tool, effect, answer, verb
):
    known.groups.add(Group.objects.create(name="callers"))
    tool.call_rights.create(group=known.groups.get())
    rule_in_force(tool, effect, pk=4321)
    call = arrive(answer=answer)

    page = text_of(known, call)
    response = client_of(known).get(url("state", call))

    assert "by a rule, " in page
    notice = response.json()["notice"]
    assert notice == f"While you were reading, a rule {verb} this call."
    for text in (page, response.content.decode()):
        assert "4321" not in text
        assert "version" not in text


def refused_by_the_decider(call, decider):
    decide(
        call,
        decider,
        Decision.Outcome.REFUSED,
        "Too late",
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )
    Decision.objects.update(decided_at=NOON)


def changed(call, decider):
    change_arguments(call)


@pytest.mark.parametrize(
    ("change", "status", "short", "notice"),
    [
        (
            refused_by_the_decider,
            "refused",
            "Already decided.",
            "While you were reading, decider refused this call.",
        ),
        (
            changed,
            "pending",
            "Content changed.",
            "The content of this call changed while you were reading. Read it again.",
        ),
    ],
)
def test_the_open_page_of_the_requester_follows_the_call(
    known, decider, change, status, short, notice
):
    call = arrive()
    state_url = state_url_of(known, call)
    change(call, decider)

    state = client_of(known).get(state_url).json()

    assert (state["status"], state["short"], state["notice"]) == (status, short, notice)
    assert state["content_changed"] is (change is changed)
    assert state["closed"] is (status != "pending")
    assert state["decisions"] == []


def test_the_requester_is_told_once_that_the_deadline_passed(known, monkeypatch):
    call = arrive()
    client = client_of(known)
    opened_before = state_url_of(known, call)
    after = call.deadline + timedelta(seconds=1)
    monkeypatch.setattr(timezone, "now", lambda: after)
    opened_after = state_url_of(known, call)

    before, later = (client.get(u).json() for u in (opened_before, opened_after))

    assert before["notice"] == "The deadline passed: the call will not go out."
    assert (later["notice"], later["label"], later["short"]) == ("", "", "")


def test_one_address_gives_the_page_of_the_right_that_the_requester_has_now(
    known, tool
):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(rights_class=Call.RightsClass.WITHIN)
    own_right = allow_decisions(known, tool)
    client = client_of(known)

    to_decide = client.get(url("decision", call))
    known.groups.remove(own_right)
    to_read = client.get(url("decision", call))
    state = client.get(to_decide.context["state_url"]).json()

    asked = "You did not ask for this?"
    assert "<form" in to_decide.content.decode().split("<main")[1]
    assert asked in to_decide.content.decode()
    assert "<form" not in to_read.content.decode().split("<main")[1]
    assert asked in to_read.content.decode()
    assert state["decisions"] == []
    assert state["notice"] == (
        "You may not decide this call any more. Load the page again."
    )


def test_the_page_to_decide_a_call_of_another_person_does_not_ask_who_asked(
    known, decider
):
    assert "You did not ask for this?" not in text_of(decider, arrive())


@pytest.mark.parametrize(
    ("contact", "whom"),
    [
        (
            "sup" + chr(0x202E) + "port",
            "Tell the group sup\\u202eport, contact of the agent assistant.",
        ),
        (None, "Tell an administrator: the agent assistant has no contact."),
    ],
    ids=["a contact group", "no contact"],
)
@pytest.mark.parametrize("may_decide", [True, False])
def test_the_page_says_whom_to_tell(known, tool, contact, whom, may_decide):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(rights_class=Call.RightsClass.WITHIN)
    if contact:
        Agent.objects.update(contact=Group.objects.create(name=contact))
    if may_decide:
        allow_decisions(known, tool)

    assert whom in text_of(known, call)


def test_only_a_call_that_waits_says_that_it_can_still_be_refused(known, decider):
    waits, closed = arrive(), arrive()
    refused_by_the_decider(closed, decider)
    can_refuse = "a person who decides it can still refuse it."

    shown = [can_refuse in text_of(known, call) for call in (waits, closed)]

    assert shown == [True, False]


def test_the_row_of_a_call_in_my_name_leads_to_its_page(known):
    call = arrive()

    page = client_of(known).get(
        reverse("reststroke_inbox:follow_up_view", args=["mine"])
    )

    assert f'href="{url("decision", call)}"' in page.content.decode()
