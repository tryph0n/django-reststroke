import re
from datetime import timedelta

import pytest
from agents import make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from inbox_helpers import arrive, client_of, person
from tools import reviewed_tool

from reststroke.calls.arrivals import NOT_ALLOWED
from reststroke.calls.decisions import decide
from reststroke.calls.expiries import expire_calls
from reststroke.calls.forwards import forward_call
from reststroke.models import Agent, Call, CallRight, Decision, Rule, Tool
from reststroke.pages.reasons import reason_label
from reststroke.rights import DECLARATION_CHANGED
from reststroke.rules.evaluation import REFUSED_BY_RULE
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ACCEPT = Decision.Outcome.ACCEPTED
REFUSE = Decision.Outcome.REFUSED
RULE = object()
NONE = ("", "")


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


@pytest.fixture
def known(tool):
    make_agent()
    return get_user_model().objects.create_user("requester")


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def named_response(user, settings=None):
    if settings is not None:
        settings.LANGUAGE_CODE = "en"
    response = client_of(user).get(reverse("reststroke_inbox:mine"))
    assert response.status_code == 200
    return response


def accepted_by(call, user):
    decide(call, user, ACCEPT, fingerprint=call.compute_fingerprint())


def forwarded_by_a_rule(known, tool, decider):
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=tool, group=group)
    known.groups.add(group)
    Rule.objects.create(tool=tool, effect=Rule.Effect.ACCEPT)
    call = arrive(known, answer="yes")
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call, (RULE, "")


def refused_by_a_person(known, tool, decider):
    call = arrive(known)
    decide(call, decider, REFUSE, "Too late", fingerprint=call.compute_fingerprint())
    return call, ("decider", "Too late")


def refused_by_a_rule(known, tool, decider):
    Rule.objects.create(tool=tool, effect=Rule.Effect.REFUSE)
    return arrive(known, answer="no"), (RULE, reason_label(REFUSED_BY_RULE))


def refused_at_arrival(known, tool, decider):
    Agent.objects.get().requesters.set([person("elsewhere")])
    return arrive(known, answer="no"), ("", NOT_ALLOWED)


def pending(known, tool, decider):
    return arrive(known), NONE


def expired(known, tool, decider):
    call = arrive(known)
    Call.objects.filter(pk=call.pk).update(deadline=timezone.now() - timedelta(1))
    assert expire_calls() == 1
    return call, NONE


def refused_before_the_forward(known, tool, decider):
    call = arrive(known)
    accepted_by(call, decider)
    Tool.objects.filter(pk=tool.pk).update(arguments={})
    assert forward_call(call.pk)[0].status == CallStatus.REFUSED
    return call, ("", reason_label(DECLARATION_CHANGED))


def waiting_again(call):
    Call.objects.filter(pk=call.pk).update(arguments={"query": "changed-7f3a"})
    assert forward_call(call.pk)[0].status == CallStatus.PENDING


def expired_after_an_acceptance(known, tool, decider):
    call = arrive(known)
    accepted_by(call, decider)
    waiting_again(call)
    Call.objects.filter(pk=call.pk).update(deadline=timezone.now() - timedelta(1))
    assert expire_calls() == 1
    return call, NONE


def pending_again_after_a_change(known, tool, decider):
    call = arrive(known)
    accepted_by(call, decider)
    waiting_again(call)
    return call, NONE


@pytest.mark.parametrize(
    "build",
    [
        forwarded_by_a_rule,
        refused_by_a_person,
        refused_by_a_rule,
        refused_at_arrival,
        pending,
        expired,
        refused_before_the_forward,
        expired_after_an_acceptance,
        pending_again_after_a_change,
    ],
    ids=lambda case: case.__name__,
)
def test_decided_by_and_the_reason_are_right_for_each_way_a_call_can_end(
    known, tool, decider, build
):
    call, (by, reason) = build(known, tool, decider)

    (row,) = named_response(known).context["rows"]

    if by is RULE:
        by = f"règle {Rule.objects.get().pk}"
    assert row.call.pk == call.pk
    assert (row.decided_by, row.reason) == (by, reason)


def test_the_page_lists_the_calls_of_the_reader_newest_first(known, decider):
    other = get_user_model().objects.create_user("other")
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

    def add_three_calls():
        arrive(known)
        call = arrive(known)
        decide(call, decider, REFUSE, "reason", fingerprint=call.compute_fingerprint())

    refused_at_arrival(known, None, decider)
    Agent.objects.get().requesters.set([known])
    add_three_calls()
    one = count()
    for _ in range(2):
        add_three_calls()

    assert count() == one
