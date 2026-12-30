import re
from datetime import UTC, datetime, timedelta
from html import unescape

import pytest
from arrival_requests import change_arguments
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import time_format
from django.utils.timezone import localtime
from inbox_calls import accepted_by
from inbox_helpers import arrive, url
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, client_of, search_tool, staff

from reststroke.agent_entries import stop_agent
from reststroke.calls.decisions import decide
from reststroke.calls.expiries import expire_calls
from reststroke.calls.forwards import forward_call
from reststroke.models import AuditEntry, Call, Decision, Rule
from reststroke.statuses import CallStatus
from reststroke.utils.codes import AGENT_DISABLED

pytestmark = pytest.mark.django_db

NOON = datetime(2026, 3, 10, 12, tzinfo=UTC)
BOTH = ["accepted", "refused"]
READING = "While you were reading,"
NOT_SENT = "Your text is not sent."
DECIDED = "Already decided."
PASSED = (
    "The deadline passed: the call will not go out. You can still refuse it with a "
    "reason."
)


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return search_tool()


def decider_of(name, tool):
    user = staff(name, ("view_call",))
    allow_decisions(user, tool)
    return user


@pytest.fixture
def reader(tool):
    return decider_of("reader", tool)


@pytest.fixture
def other(tool):
    return decider_of("other", tool)


@pytest.fixture
def call(tool, reader, other):
    make_known(tool, call_right=False)
    return arrive()


def admin_page(outcome, call):
    return reverse(f"admin:reststroke_call_{outcome}", args=[call.pk])


def state_url_on(client, page):
    """Open the page, and return the URL that it asks while it is open."""
    return client.get(page).context["state_url"]


def refused_by(call, user):
    decide(
        call,
        user,
        Decision.Outcome.REFUSED,
        "Too late",
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )


def accepted_in_turn_by(call, *users):
    """Accept a call that needs one approval of each of these persons."""
    Call.objects.filter(pk=call.pk).update(approvals_needed=len(users))
    call.refresh_from_db()
    for user in users:
        accepted_by(call, user)


def nothing(call, reader, other):
    pass


def refused_by_the_other(call, reader, other):
    refused_by(call, other)
    Decision.objects.update(decided_at=NOON)


def accepted_by_the_other(call, reader, other):
    accepted_by(call, other)
    Decision.objects.update(decided_at=NOON)


def accepted_then_changed(call, reader, other):
    accepted_by(call, other)
    change_arguments(call)
    assert forward_call(call.pk)[0].status == CallStatus.PENDING


def accepted_and_forwarded_with_a_failure(call, reader, other):
    accepted_by_the_other(call, reader, other)
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    Call.objects.filter(pk=call.pk).update(outcome=Call.Outcome.FAILED)


def expire(call, reader, other):
    Call.objects.filter(pk=call.pk).update(
        deadline=timezone.now() - timedelta(seconds=1)
    )
    assert expire_calls() == 1


def change_the_content(call, reader, other):
    change_arguments(call)


def approve_one_of_two(call, reader, other):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    call.refresh_from_db()
    accepted_by(call, other)


def approve_in_another_tab(call, reader, other):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    call.refresh_from_db()
    accepted_by(call, reader)


def activate_a_rule_that_needs_two(call, reader, other):
    rule_in_force(call.tool, Rule.Effect.ASK, pk=77, approvals_needed=2)


@pytest.mark.parametrize(
    ("change", "status", "label", "short", "notice", "decisions", "final"),
    [
        (nothing, "pending", "", "", "", BOTH, False),
        (
            refused_by_the_other,
            "refused",
            "Refused on March 10, 2026, 1 p.m.",
            DECIDED,
            f"{READING} other refused this call. {NOT_SENT}",
            [],
            True,
        ),
        (
            accepted_by_the_other,
            "accepted",
            "Accepted on March 10, 2026, 1 p.m.",
            DECIDED,
            f"{READING} other accepted this call. {NOT_SENT}",
            [],
            False,
        ),
        (
            accepted_and_forwarded_with_a_failure,
            "forwarded",
            "Accepted on March 10, 2026, 1 p.m.",
            DECIDED,
            f"{READING} other accepted this call. {NOT_SENT}",
            [],
            True,
        ),
        (
            expire,
            "expired",
            "Expired",
            "Expired.",
            f"{READING} this call expired. It will not go out.",
            [],
            True,
        ),
        *(
            (
                change,
                "pending",
                "Content changed",
                "Content changed.",
                (
                    "The content of this call changed while you were reading. Read it "
                    "again before you decide: your text is kept."
                ),
                [],
                False,
            )
            for change in (change_the_content, accepted_then_changed)
        ),
        (
            approve_one_of_two,
            "pending",
            "",
            "",
            f"{READING} other gave their approval. 1 missing.",
            BOTH,
            False,
        ),
        (
            approve_in_another_tab,
            "pending",
            "",
            "",
            (
                "You already accepted this call: it waits for the acceptance of other "
                "persons.\nApprovals: 1 of 2\nNumber set by: the tool\n"
                "Accepted by: reader (you)"
            ),
            ["refused"],
            False,
        ),
        (
            activate_a_rule_that_needs_two,
            "pending",
            "",
            "",
            "Approvals: 0 of 2\nNumber set by: rule 77, version 1",
            BOTH,
            False,
        ),
    ],
)
def test_an_open_page_learns_what_changed_and_what_it_can_still_decide(
    call, reader, other, change, status, label, short, notice, decisions, final
):
    client = client_of(reader)
    state_url = state_url_on(client, url("decision", call))
    change(call, reader, other)

    assert client.get(state_url).json() == {
        "status": status,
        "label": label,
        "short": short,
        "notice": notice,
        "decisions": decisions,
        "content_changed": short == "Content changed.",
        "closed": status != "pending",
        "final": final,
    }


def test_a_refusal_by_reststroke_says_why_and_the_status_of_today_has_no_date(
    call, reader, other
):
    client = client_of(reader)
    state_url = state_url_on(client, url("decision", call))
    stop_agent(call.agent, other)
    refused_at = AuditEntry.objects.get(
        call=call, reason_code=AGENT_DISABLED
    ).created_at

    state = client.get(state_url).json()

    assert state["label"] == f"Refused at {time_format(localtime(refused_at))}"
    assert state["notice"] == (
        f"{READING} reststroke refused this call: the agent is disabled. {NOT_SENT}"
    )


@pytest.mark.parametrize(
    ("change", "notice"),
    [
        (accepted_by_the_other, f"{READING} other accepted this call."),
        (
            change_the_content,
            (
                "The content of this call changed while you were reading. Read it "
                "again before you decide."
            ),
        ),
    ],
)
def test_a_page_with_no_field_for_a_text_is_told_nothing_of_a_text(
    call, reader, other, change, notice
):
    client = client_of(reader)
    state_url = state_url_on(client, admin_page("accept", call))
    change(call, reader, other)

    assert client.get(state_url).json()["notice"] == notice


def test_a_deadline_that_passes_leaves_the_refusal_and_is_told_once(
    call, reader, monkeypatch
):
    client = client_of(reader)
    opened_before = state_url_on(client, url("decision", call))
    after = call.deadline + timedelta(seconds=1)
    monkeypatch.setattr(timezone, "now", lambda: after)
    opened_after = state_url_on(client, url("decision", call))

    before, later = (client.get(u).json() for u in (opened_before, opened_after))

    assert (before["notice"], before["short"]) == (PASSED, "Deadline passed.")
    assert before["label"].startswith("Deadline passed at ")
    assert (later["notice"], later["short"], later["label"]) == ("", "", "")
    assert before["decisions"] == later["decisions"] == ["refused"]
    refusal = {
        "fingerprint": call.compute_fingerprint(),
        "reason": "other",
        "details": "Too late",
    }
    client.post(url("refuse", call), refusal)
    assert Decision.objects.get().reason == "Too late"


def test_the_page_of_a_person_who_accepted_is_told_that_the_deadline_passed(
    call, reader, monkeypatch
):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    call.refresh_from_db()
    accepted_by(call, reader)
    client = client_of(reader)
    state_url = state_url_on(client, url("decision", call))
    before = client.get(state_url).json()
    after = call.deadline + timedelta(seconds=1)
    monkeypatch.setattr(timezone, "now", lambda: after)

    state = client.get(state_url).json()

    assert (before["notice"], before["decisions"]) == ("", ["refused"])
    assert (state["notice"], state["decisions"]) == (PASSED, ["refused"])


def test_a_page_that_shows_the_approvals_is_told_nothing_until_they_change(
    call, reader, other
):
    approve_one_of_two(call, reader, other)
    client = client_of(reader)

    state = client.get(state_url_on(client, url("decision", call))).json()

    assert (state["notice"], state["decisions"]) == ("", BOTH)


def test_both_decision_pages_of_the_admin_are_told_that_the_deadline_passed(
    call, reader, monkeypatch
):
    client = client_of(reader)
    addresses = [
        state_url_on(client, admin_page(outcome, call))
        for outcome in ("accept", "refuse")
    ]
    after = call.deadline + timedelta(seconds=1)
    monkeypatch.setattr(timezone, "now", lambda: after)

    states = [client.get(address).json() for address in addresses]

    assert [state["notice"] for state in states] == [PASSED, PASSED]
    assert [state["decisions"] for state in states] == [["refused"], ["refused"]]


@pytest.mark.parametrize("site", ["inbox", "admin"])
def test_a_refresh_only_reads_the_database_and_no_cache_keeps_it(
    call, reader, other, site
):
    client = client_of(reader)
    page = url("decision", call) if site == "inbox" else admin_page("accept", call)
    state_url = state_url_on(client, page)
    refused_by(call, other)

    with CaptureQueriesContext(connection) as captured:
        response = client.get(state_url)

    assert response.json()["status"] == "refused"
    assert {query["sql"].split()[0] for query in captured} == {"SELECT"}
    assert "no-store" in response["Cache-Control"]


def test_the_state_of_an_accepted_call_makes_no_query_per_approver(
    call, tool, reader, other
):
    accepted_in_turn_by(call, other)
    by_three = arrive()
    accepted_in_turn_by(
        by_three, *(decider_of(name, tool) for name in ("first", "second", "third"))
    )
    client = client_of(reader)
    client.get(url("state", call))

    with CaptureQueriesContext(connection) as one:
        assert "other accepted" in client.get(url("state", call)).json()["notice"]
    with CaptureQueriesContext(connection) as three:
        notice = client.get(url("state", by_three)).json()["notice"]

    assert "third accepted" in notice
    assert len(three) == len(one)


@pytest.mark.parametrize(
    ("state_url", "login"),
    [
        (lambda call: url("state", call), "login"),
        (lambda call: admin_page("state", call), "admin:login"),
    ],
    ids=["inbox", "admin"],
)
def test_the_state_of_a_call_needs_a_signed_in_person(call, state_url, login):
    response = Client().get(state_url(call))

    assert response.status_code == 302
    assert response.url.startswith(reverse(login))


def test_the_admin_state_needs_the_view_permission_and_the_right_to_decide(call, tool):
    viewer = staff("viewer", ("view_call",))
    blind = staff("blind", ())
    allow_decisions(blind, tool)

    statuses = [
        client_of(user).get(admin_page("state", call)).status_code
        for user in (viewer, blind)
    ]

    assert statuses == [403, 403]


def region_urls(page):
    """Return each URL that the script reads from the page, as a browser reads it."""
    found = re.findall(r'data-reststroke-refresh="([^"]*)"', page.content.decode())
    return [unescape(value) for value in found]


@pytest.mark.parametrize(
    ("site", "outcomes"), [("inbox", BOTH), ("admin", ["refused"])]
)
def test_the_page_of_a_waiting_call_gives_the_script_what_it_reads(
    call, reader, site, outcomes
):
    path = url("decision", call) if site == "inbox" else admin_page("refuse", call)

    page = client_of(reader).get(path)

    html = page.content.decode()
    assert region_urls(page) == [page.context["state_url"]]
    assert re.findall(r'data-reststroke-status="([^"]*)"', html) == ["pending"]
    found = re.findall(r'data-reststroke-outcome="([^"]*)"', html)
    assert set(found) == set(outcomes)


def test_the_page_of_a_call_that_does_not_wait_asks_nothing(call, reader, other):
    refused_by(call, other)

    page = client_of(reader).get(url("decision", call))

    assert page.status_code == 200
    assert region_urls(page) == []
