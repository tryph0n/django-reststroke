import re
from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from inbox_calls import (
    accepted_by,
    expired_after_an_acceptance,
    refused_above_the_daily_limit,
    refused_at_arrival,
    refused_before_the_forward,
    waiting_again,
)
from inbox_helpers import arrive
from requesters import make_known
from rules import rule_in_force
from tools import client_of, person, search_tool

from reststroke.calls.arrivals import DAILY_LIMIT_REACHED
from reststroke.calls.decisions import decide
from reststroke.calls.expiries import expire_calls
from reststroke.calls.forwards import forward_call
from reststroke.models import Agent, Call, CallRight, Decision, Rule
from reststroke.pages.reasons import reason_label
from reststroke.rights import DECLARATION_CHANGED
from reststroke.rules.evaluation import REFUSED_BY_RULE
from reststroke.statuses import CallStatus
from reststroke.utils.codes import NOT_ALLOWED

pytestmark = pytest.mark.django_db

REFUSE = Decision.Outcome.REFUSED
RULE = object()
NONE = ("", "")


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def named_response(user, settings=None):
    if settings is not None:
        settings.LANGUAGE_CODE = "en"
    response = client_of(user).get(reverse("reststroke_inbox:mine"))
    assert response.status_code == 200
    return response


def forwarded_by_a_rule(known, tool, decider):
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=tool, group=group)
    known.groups.add(group)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    call = arrive(known, answer="yes")
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def refused_by_a_person(known, tool, decider):
    call = arrive(known)
    decide(call, decider, REFUSE, "Too late", fingerprint=call.compute_fingerprint())
    return call


def refused_by_a_rule(known, tool, decider):
    rule_in_force(tool, Rule.Effect.REFUSE)
    return arrive(known, answer="no")


def pending(known, tool, decider):
    return arrive(known)


def expired(known, tool, decider):
    call = arrive(known)
    Call.objects.filter(pk=call.pk).update(deadline=timezone.now() - timedelta(1))
    assert expire_calls() == 1
    return call


def pending_again_after_a_change(known, tool, decider):
    call = arrive(known)
    accepted_by(call, decider)
    waiting_again(call)
    return call


@pytest.mark.parametrize(
    ("build", "expected"),
    [
        (forwarded_by_a_rule, (RULE, "")),
        (refused_by_a_person, ("decider", "Too late")),
        (refused_by_a_rule, (RULE, reason_label(REFUSED_BY_RULE))),
        (refused_at_arrival, ("", NOT_ALLOWED)),
        (refused_above_the_daily_limit, ("", reason_label(DAILY_LIMIT_REACHED))),
        (pending, NONE),
        (expired, NONE),
        (refused_before_the_forward, ("", reason_label(DECLARATION_CHANGED))),
        (expired_after_an_acceptance, NONE),
        (pending_again_after_a_change, NONE),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_decided_by_and_the_reason_are_right_for_each_way_a_call_can_end(
    known, tool, decider, build, expected
):
    call = build(known, tool, decider)
    by, reason = expected

    (row,) = named_response(known).context["rows"]

    if by is RULE:
        by = f"règle {Rule.objects.get().pk}, version 1"
    assert row.call.pk == call.pk
    assert (row.decided_by, row.reason) == (by, reason)


@pytest.mark.parametrize("calls", [1, 0])
@pytest.mark.parametrize("language", ["en", "fr"])
def test_the_page_shows_the_list_text_or_the_empty_text_in_each_language(
    known, settings, language, calls
):
    settings.LANGUAGE_CODE = language
    for _ in range(calls):
        arrive(known)
    texts = {
        "en": (
            "The calls that name you as the requester, newest first, and what was decided.",
            "No call names you as the requester.",
        ),
        "fr": (
            "Les appels qui vous désignent comme demandeur, du plus récent au plus ancien, et ce qui en a été décidé.",
            "Aucun appel ne vous désigne comme demandeur.",
        ),
    }[language]

    page = client_of(known).get(reverse("reststroke_inbox:mine")).content.decode()

    assert texts[0] in page
    assert (texts[1] in page) is (calls == 0)


def test_the_page_lists_the_calls_of_the_reader_newest_first(known, decider):
    other = person("other")
    Agent.objects.get().requesters.add(other)
    older, newer = arrive(known), arrive(known)
    arrive(known, requester="other")

    rows = named_response(known).context["rows"]

    assert [row.call.pk for row in rows] == [newer.pk, older.pk]


def test_a_reason_shows_in_its_visible_form_and_a_call_without_one_shows_a_dash(
    known, decider, settings
):
    refused, waiting = arrive(known), arrive(known)
    decide(
        refused,
        decider,
        REFUSE,
        "no" + chr(0x202E) + "way",
        fingerprint=refused.compute_fingerprint(),
    )

    page = named_response(known, settings).content.decode()

    cells = re.findall(r"<td>([^<]*)</td>", page)
    assert str(waiting.pk) in cells
    assert "no\\u202eway" in cells
    assert cells.count("—") == 2


def test_the_rows_hold_no_link_to_the_decision_page(known, decider):
    call = arrive(known)

    page = named_response(known).content.decode()

    assert f"calls/{call.pk}" not in page
    assert "<a href" not in page.split("<tbody>")[1]


def test_the_tab_shows_to_every_person_and_is_the_current_page(known, settings):
    page = named_response(known, settings).content.decode()

    assert re.search(
        rf'<a class="reststroke-tab" href="{reverse("reststroke_inbox:mine")}"'
        r' aria-current="page">Calls in my name</a>',
        page,
    )
    assert "Calls to decide" not in page


def test_a_person_who_may_decide_no_tool_goes_to_this_page_from_the_list(known):
    list_url = reverse("reststroke_inbox:list")

    response = client_of(known).get(list_url)

    assert response.status_code == 302
    assert response.url == reverse("reststroke_inbox:mine")


def test_a_person_who_may_decide_a_tool_stays_on_the_list(decider):
    response = client_of(decider).get(reverse("reststroke_inbox:list"))

    assert response.status_code == 200


def test_the_number_of_queries_does_not_grow_with_the_number_of_rows(known, decider):
    def count():
        client = client_of(known)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse("reststroke_inbox:mine"))
        return len(queries)

    def add_four_calls():
        arrive(known)
        call = arrive(known)
        decide(call, decider, REFUSE, "reason", fingerprint=call.compute_fingerprint())
        refused_above_the_daily_limit(known, None, decider)

    refused_at_arrival(known, None, decider)
    Agent.objects.get().requesters.set([known])
    add_four_calls()
    one = count()
    for _ in range(2):
        add_four_calls()

    assert count() == one
