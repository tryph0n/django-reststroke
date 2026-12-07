import itertools
import re
from datetime import timedelta

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connections
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape
from gate_keys import gate_client
from tools import reviewed_tool

from reststroke.calls.arrivals import NOT_ALLOWED
from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    DEADLINE_PASSED,
    FINGERPRINT_MISMATCH,
    decide,
)
from reststroke.calls.expiries import expire_calls
from reststroke.calls.forwards import forward_call
from reststroke.models import (
    Agent,
    AuditEntry,
    Call,
    Decision,
    DecisionRight,
    OwnCallRight,
    Rule,
    Tool,
)
from reststroke.pages.decision_messages import (
    DECISION_DONE,
    DECISION_MESSAGES,
    NO_FINGERPRINT_MESSAGE,
)
from reststroke.pages.reasons import reason_label
from reststroke.rights import (
    DECLARATION_CHANGED,
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
)
from reststroke.rules.evaluation import REFUSED_BY_RULE
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "arguments-7f3a"},
    "session_reference": "session-1",
}
ACCEPTED_MESSAGE = str(DECISION_DONE[Decision.Outcome.ACCEPTED])
REFUSED_MESSAGE = str(DECISION_DONE[Decision.Outcome.REFUSED])
DECIDED_MESSAGE = str(DECISION_MESSAGES[ALREADY_DECIDED])
CHANGED_MESSAGE = str(DECISION_MESSAGES[FINGERPRINT_MISMATCH])
DEADLINE_MESSAGE = str(DECISION_MESSAGES[DEADLINE_PASSED])
MISSING_FINGERPRINT_MESSAGE = str(NO_FINGERPRINT_MESSAGE)
REASON_NEEDED_MESSAGE = "Un motif est nécessaire pour refuser un appel."
DEADLINE_PASSED_TEXT = "date limite passée"
origins = itertools.count(1)


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


@pytest.fixture
def known(tool):
    make_agent()
    return get_user_model().objects.create_user("requester")


def person(name, tool=None):
    """Create a user, with the right to decide the calls to ``tool`` if given."""
    user = get_user_model().objects.create_user(name)
    if tool is not None:
        group = Group.objects.create(name=f"{name}-group")
        DecisionRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    return user


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def client_of(user, **options):
    client = Client(**options)
    client.force_login(user)
    return client


def arrive(known, answer="pending", **changes):
    response = gate_client().post(
        reverse("reststroke:arrival"),
        {**BODY, "origin_reference": f"origin-{next(origins)}", **changes},
        content_type="application/json",
    )
    assert response.status_code == 201
    assert response.json()["answer"] == answer
    return Call.objects.get(pk=response.json()["call"])


@pytest.fixture
def call(known):
    return arrive(known)


def url(name, call):
    return reverse(f"reststroke_inbox:{name}", args=[call.pk])


def form_value(response, name):
    found = re.search(
        rf'name="{name}" value="([0-9a-zA-Z]*)"', response.content.decode()
    )
    assert found
    return found.group(1)


def last_entry(call):
    return AuditEntry.objects.filter(call=call).last()


def assert_untouched(call, entries=0):
    """Check the call is pending, undecided, with ``entries`` refused attempts."""
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    attempts = AuditEntry.objects.filter(call=call).exclude(reason_code="")
    assert attempts.count() == entries


@pytest.mark.parametrize(
    ("name", "data", "status", "message"),
    [
        ("accept", {}, CallStatus.ACCEPTED, ACCEPTED_MESSAGE),
        ("refuse", {"reason": "Out of scope"}, CallStatus.REFUSED, REFUSED_MESSAGE),
    ],
)
def test_a_person_who_may_decide_opens_the_page_and_decides(
    call, decider, name, data, status, message
):
    client = client_of(decider, enforce_csrf_checks=True)
    page = client.get(url("decision", call))
    assert page.status_code == 200
    assert "arguments-7f3a" in page.content.decode()

    response = client.post(
        url(name, call),
        {
            "csrfmiddlewaretoken": form_value(page, "csrfmiddlewaretoken"),
            "fingerprint": form_value(page, "fingerprint"),
            **data,
        },
        follow=True,
    )

    assert response.redirect_chain == [(url("decision", call), 302)]
    assert escape(message) in response.content.decode()
    call.refresh_from_db()
    assert call.status == status
    decision = Decision.objects.get()
    assert (decision.decided_by, decision.reason) == (decider, data.get("reason", ""))


@pytest.mark.parametrize("name", ["accept", "refuse"])
def test_a_get_or_a_post_without_a_csrf_token_changes_nothing(call, decider, name):
    client = client_of(decider, enforce_csrf_checks=True)

    get = client.get(url(name, call))
    post = client.post(
        url(name, call),
        {"fingerprint": call.compute_fingerprint(), "reason": "No"},
    )

    assert get.status_code == 302
    assert post.status_code == 403
    assert_untouched(call)


@pytest.mark.parametrize("login", ["anonymous", "inactive"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_a_person_who_is_not_logged_in_goes_to_the_login_page(
    call, decider, login, method
):
    client = Client()
    if login == "inactive":
        client.force_login(decider)
        decider.is_active = False
        decider.save()

    response = getattr(client, method)(
        url("accept", call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 302
    assert response.url.startswith(reverse("admin:login"))
    assert_untouched(call)


def requester_above_rights(known, tool, decider):
    known.groups.set(decider.groups.all())
    return known


def requester_of_a_reserved_call(known, tool, decider):
    known.groups.set(decider.groups.all())
    OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="own"))
    return known


def person_without_right(known, tool, decider):
    return person("viewer")


@pytest.mark.parametrize(
    ("who", "code", "above"),
    [
        (person_without_right, NO_RIGHT_TO_DECIDE, True),
        (requester_above_rights, OWN_CALL_ABOVE_RIGHTS, True),
        (requester_of_a_reserved_call, OWN_CALL_RESERVED, False),
    ],
)
@pytest.mark.parametrize(
    ("name", "method"),
    [
        ("decision", "get"),
        ("accept", "post"),
        ("refuse", "post"),
    ],
)
def test_a_person_who_may_not_decide_gets_the_response_of_a_missing_call(
    known, tool, decider, who, code, above, name, method
):
    call = arrive(known)
    if not above:
        Call.objects.filter(pk=call.pk).update(rights_class=Call.RightsClass.WITHIN)
    client = client_of(who(known, tool, decider))
    data = {"fingerprint": call.compute_fingerprint(), "reason": "No"}
    missing = Call(pk=call.pk + 1000)

    response = getattr(client, method)(url(name, call), data)
    expected = getattr(client, method)(url(name, missing), data)

    assert response.status_code == expected.status_code == 404
    assert response.content == expected.content
    entries = 1 if method == "post" else 0
    assert_untouched(call, entries=entries)
    if entries:
        assert last_entry(call).reason_code == code


def test_a_decision_after_another_person_decided_changes_nothing(call, decider, tool):
    client = client_of(decider)
    fingerprint = form_value(client.get(url("decision", call)), "fingerprint")
    other = person("other", tool)
    decide(call, other, Decision.Outcome.REFUSED, "Too late", fingerprint=fingerprint)

    response = client.post(
        url("accept", call), {"fingerprint": fingerprint}, follow=True
    )

    assert escape(DECIDED_MESSAGE) in response.content.decode()
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert Decision.objects.get().decided_by == other
    assert last_entry(call).reason_code == ALREADY_DECIDED


@pytest.mark.parametrize("name", ["accept", "refuse"])
def test_a_person_who_lost_the_right_gets_the_404_response_and_the_entry_stays(
    call, decider, name, monkeypatch
):
    monkeypatch.setitem(connections.settings["default"], "ATOMIC_REQUESTS", True)
    client = client_of(decider)
    fingerprint = form_value(client.get(url("decision", call)), "fingerprint")
    decider.groups.clear()

    response = client.post(
        url(name, call), {"fingerprint": fingerprint, "reason": "No"}
    )

    assert response.status_code == 404
    assert_untouched(call, entries=1)
    assert last_entry(call).reason_code == NO_RIGHT_TO_DECIDE


PAGE_FINGERPRINT = object()


@pytest.mark.parametrize(
    ("name", "data", "deadline_seconds", "message", "code"),
    [
        ("accept", {}, 3600, MISSING_FINGERPRINT_MESSAGE, FINGERPRINT_MISMATCH),
        ("accept", {"fingerprint": "0"}, 3600, CHANGED_MESSAGE, FINGERPRINT_MISMATCH),
        (
            "accept",
            {"fingerprint": PAGE_FINGERPRINT},
            0,
            DEADLINE_MESSAGE,
            DEADLINE_PASSED,
        ),
        (
            "refuse",
            {"fingerprint": PAGE_FINGERPRINT},
            3600,
            REASON_NEEDED_MESSAGE,
            None,
        ),
        (
            "refuse",
            {"fingerprint": PAGE_FINGERPRINT, "reason": " \n\t "},
            3600,
            REASON_NEEDED_MESSAGE,
            None,
        ),
    ],
    ids=[
        "no-fingerprint",
        "other-fingerprint",
        "deadline",
        "no-reason",
        "blank-reason",
    ],
)
def test_a_refused_decision_says_why_and_changes_nothing(
    known, decider, settings, name, data, deadline_seconds, message, code
):
    settings.RESTSTROKE_DEADLINE_SECONDS = deadline_seconds
    call = arrive(known)
    if "fingerprint" in data and data["fingerprint"] is PAGE_FINGERPRINT:
        data = {**data, "fingerprint": call.compute_fingerprint()}

    response = client_of(decider).post(url(name, call), data, follow=True)

    assert escape(message) in response.content.decode()
    assert_untouched(call, entries=0 if code is None else 1)
    if code:
        assert last_entry(call).reason_code == code


@pytest.mark.parametrize(
    ("state", "accept", "refuse"),
    [
        ("pending", True, True),
        ("deadline", False, True),
        ("decided", False, False),
    ],
)
def test_the_page_offers_only_the_decisions_that_are_open(
    known, decider, settings, state, accept, refuse
):
    settings.RESTSTROKE_DEADLINE_SECONDS = 0 if state == "deadline" else 3600
    call = arrive(known)
    if state == "decided":
        decide(
            call,
            decider,
            Decision.Outcome.REFUSED,
            "No",
            fingerprint=call.compute_fingerprint(),
        )

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert (f'action="{url("accept", call)}"' in page) is accept
    assert (f'action="{url("refuse", call)}"' in page) is refuse
    assert (escape(DECIDED_MESSAGE) in page) is (state == "decided")


BIDI = chr(0x202E)
ACCEPT = Decision.Outcome.ACCEPTED
REFUSE = Decision.Outcome.REFUSED
RULE = object()


def accepted_by(call, user):
    decide(call, user, ACCEPT, fingerprint=call.compute_fingerprint())


def waiting_again(call):
    Call.objects.filter(pk=call.pk).update(arguments={"query": "changed-7f3a"})
    assert forward_call(call.pk)[0].status == CallStatus.PENDING


def accepted_by_the_reader(known, tool, decider, settings):
    call = arrive(known)
    accepted_by(call, decider)
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def refused_by_another_person(known, tool, decider, settings):
    call = arrive(known)
    decide(
        call,
        person("other", tool),
        REFUSE,
        "Too late",
        fingerprint=call.compute_fingerprint(),
    )
    return call


def refused_by_a_rule(known, tool, decider, settings):
    Rule.objects.create(tool=tool, effect=Rule.Effect.REFUSE)
    return arrive(known, answer="no")


def refused_at_arrival(known, tool, decider, settings):
    Agent.objects.get().requesters.set([person("elsewhere")])
    return arrive(known, answer="no")


def expired_with_no_decision(known, tool, decider, settings):
    settings.RESTSTROKE_DEADLINE_SECONDS = 0
    call = arrive(known)
    assert expire_calls() == 1
    return call


def refused_before_the_forward(known, tool, decider, settings):
    call = arrive(known)
    accepted_by(call, decider)
    Tool.objects.filter(pk=tool.pk).update(arguments={})
    assert forward_call(call.pk)[0].status == CallStatus.REFUSED
    return call


def expired_after_an_acceptance(known, tool, decider, settings):
    call = arrive(known)
    accepted_by(call, decider)
    waiting_again(call)
    past = timezone.now() - timedelta(seconds=1)
    Call.objects.filter(pk=call.pk).update(deadline=past)
    assert expire_calls() == 1
    return call


@pytest.mark.parametrize(
    ("build", "expected"),
    [
        (accepted_by_the_reader, (ACCEPT, "decider (vous)", None)),
        (refused_by_another_person, (REFUSE, "other", "Too late")),
        (refused_by_a_rule, (REFUSE, RULE, reason_label(REFUSED_BY_RULE))),
        (refused_at_arrival, ("", "", NOT_ALLOWED)),
        (expired_with_no_decision, ("", "", None)),
        (refused_before_the_forward, ("", "", reason_label(DECLARATION_CHANGED))),
        (expired_after_an_acceptance, ("", "", None)),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_a_closed_call_shows_the_decision_that_closed_it(
    known, tool, decider, settings, build, expected
):
    call = build(known, tool, decider, settings)

    closing = client_of(decider).get(url("decision", call)).context["closing"]

    outcome, by, reason = expected
    if by is RULE:
        by = f"règle {Rule.objects.get().pk}"
    assert (closing.outcome, closing.by, closing.reason) == (outcome, by, reason)
    assert (closing.at is not None) is bool(outcome)


def test_the_title_and_the_heading_show_a_hidden_character_as_an_escape(call, decider):
    Call.objects.filter(pk=call.pk).update(tool_name=f"se{BIDI}arch")

    page = client_of(decider).get(url("decision", call)).content.decode()

    assert BIDI not in page
    assert page.count("docs/se\\u202earch #") == 2


def test_a_refusal_with_no_reason_shows_the_error_at_the_field_and_decides_nothing(
    call, decider
):
    response = client_of(decider).post(url("refuse", call), {"fingerprint": "0"})
    page = response.content.decode()

    assert response.status_code == 200
    assert response.context["fingerprint"] == call.compute_fingerprint()
    assert f'name="fingerprint" value="{call.compute_fingerprint()}"' in page
    assert 'aria-invalid="true"' in page
    assert 'aria-describedby="reason-help reason-error"' in page
    assert re.search(rf'<p id="reason-error"[^>]*>{REASON_NEEDED_MESSAGE}</p>', page)
    assert_untouched(call)


def test_the_next_call_is_the_oldest_other_call_and_is_absent_when_there_is_none(
    known, decider
):
    first, second, third = (arrive(known) for _ in range(3))
    client = client_of(decider)

    before = client.get(url("decision", first)).content.decode()
    from_first = client.get(url("decision", first)).context["next_call"]
    from_second = client.get(url("decision", second)).context["next_call"]
    past = timezone.now() - timedelta(seconds=1)
    Call.objects.filter(pk=second.pk).update(deadline=past)
    after = client.get(url("decision", first)).content.decode()
    Call.objects.filter(pk__in=[second.pk, third.pk]).update(status=CallStatus.EXPIRED)
    alone = client.get(url("decision", first)).context["next_call"]

    assert from_first.call == second
    assert from_first.url == url("decision", second)
    assert from_second.call == first
    assert alone is None
    assert DEADLINE_PASSED_TEXT not in before
    assert DEADLINE_PASSED_TEXT in after


@pytest.mark.parametrize(
    ("name", "data", "role"),
    [
        ("accept", {}, "status"),
        ("refuse", {}, "alert"),
    ],
)
def test_a_decision_done_is_a_status_banner_and_an_error_is_an_alert(
    call, decider, name, data, role
):
    fingerprint = call.compute_fingerprint()
    response = client_of(decider).post(
        url(name, call), {"fingerprint": fingerprint, **data}, follow=True
    )

    assert re.search(
        rf'<li class="reststroke-banner[^"]*" role="{role}">', response.content.decode()
    )


def test_the_page_has_the_tabs_with_the_count_and_none_is_the_current_page(
    known, decider
):
    first = arrive(known)
    arrive(known)

    page = client_of(decider).get(url("decision", first)).content.decode()

    assert re.search(
        rf'<a class="reststroke-tab" href="{reverse("reststroke_inbox:list")}">'
        r"[^<]*\(2\)</a>",
        page,
    )
    assert (
        "aria-current"
        not in re.search(r'<a class="reststroke-tab"[^>]*>', page).group()
    )
