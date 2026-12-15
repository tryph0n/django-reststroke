import re

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from inbox_calls import accepted_by, refused_at_arrival
from inbox_helpers import arrive
from requesters import make_known
from rules import rule_in_force
from tools import client_of, person, reviewed_tool, search_tool, superuser

from reststroke.calls.arrivals import NOT_ALLOWED
from reststroke.calls.decisions import decide
from reststroke.calls.forwards import forward_call
from reststroke.models import Call, CallRight, Decision, DecisionRight, Rule, Tool
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

REFUSE = Decision.Outcome.REFUSED
LIST = "reststroke_inbox:history"
HISTORY = "reststroke_inbox:tool_history"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def history_of(user, tool, **query):
    return client_of(user).get(reverse(HISTORY, args=[tool.pk]), query)


def test_a_person_who_may_decide_a_tool_sees_the_tab_the_tool_and_its_history(
    tool, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    list_url, history_url = reverse(LIST), reverse(HISTORY, args=[tool.pk])

    on_list = client_of(decider).get(list_url)
    on_history = client_of(decider).get(history_url)

    assert on_list.status_code == on_history.status_code == 200
    assert f'<a href="{history_url}">docs/search</a>' in on_list.content.decode()
    for page in (on_list, on_history):
        assert re.search(
            rf'<a class="reststroke-tab" href="{list_url}" aria-current="page">'
            r"History</a>",
            page.content.decode(),
        )
    assert on_history.context["tool_name"] == "docs/search"


def test_a_superuser_with_no_decision_right_sees_the_tool_and_its_history(tool):
    boss = superuser("boss")

    on_list = client_of(boss).get(reverse(LIST))

    assert on_list.status_code == 200
    assert [row.name for row in on_list.context["rows"]] == ["docs/search"]
    assert history_of(boss, tool).status_code == 200


def test_the_tab_comes_after_decided_and_before_calls_in_my_name(decider, settings):
    settings.LANGUAGE_CODE = "en"

    page = client_of(decider).get(reverse(LIST)).content.decode()

    tabs = re.findall(r'class="reststroke-tab"[^>]*>([^<]*)<', page)
    assert tabs[1:4] == ["Decided", "History", "Calls in my name"]


def test_without_a_right_the_tool_is_not_listed_and_its_history_is_not_found(
    tool, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    other = reviewed_tool(server="docs", name="other")
    nobody = person("nobody")

    listed = client_of(decider).get(reverse(LIST)).content.decode()
    no_list = client_of(nobody).get(reverse(LIST))
    no_right = history_of(decider, other)
    missing = client_of(decider).get(reverse(HISTORY, args=[other.pk + 1000]))
    no_tab = client_of(nobody).get(reverse("reststroke_inbox:mine"))

    assert "docs/other" not in listed
    assert no_list.status_code == no_right.status_code == missing.status_code == 404
    assert no_right.content == missing.content
    assert ">History</a>" not in no_tab.content.decode()


def test_the_history_lists_only_the_calls_to_the_tool_newest_first(
    tool, known, decider
):
    other = reviewed_tool(server="docs", name="other")
    older, newer = arrive(known), arrive(known)
    Call.objects.filter(pk=arrive(known).pk).update(tool=other)

    rows = history_of(decider, tool).context["rows"]

    assert [row.call.pk for row in rows] == [newer.pk, older.pk]


def forwarded_by_a_rule(known, tool, decider):
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=tool, group=group)
    known.groups.add(group)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    call = arrive(known, answer="yes")
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def forwarded_by_a_rule_with_no_version(known, tool, decider):
    call = forwarded_by_a_rule(known, tool, decider)
    Decision.objects.filter(call=call).update(rule_version=None)
    return call


def refused_by_a_person(known, tool, decider):
    call = arrive(known)
    decide(call, decider, REFUSE, "Too late", fingerprint=call.compute_fingerprint())
    return call


def accepted_by_a_person(known, tool, decider):
    call = arrive(known)
    accepted_by(call, decider)
    return call


def pending(known, tool, decider):
    return arrive(known)


@pytest.mark.parametrize(
    ("build", "expected"),
    [
        (forwarded_by_a_rule, ("rule {rule}, version 1", "")),
        (forwarded_by_a_rule_with_no_version, ("rule {rule}", "")),
        (accepted_by_a_person, ("decider", "")),
        (refused_by_a_person, ("decider", "Too late")),
        (refused_at_arrival, ("", NOT_ALLOWED)),
        (pending, ("", "")),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_decided_by_gives_the_person_or_the_rule_with_its_version_and_the_reason_only_for_a_refusal(
    tool, known, decider, settings, build, expected
):
    settings.LANGUAGE_CODE = "en"
    build(known, tool, decider)
    rule = Rule.objects.first()
    by, reason = expected

    response = history_of(decider, tool)
    (row,) = response.context["rows"]
    cells = re.findall(r"<td>([^<]*)</td>", response.content.decode())

    assert (row.decided_by, row.reason) == (
        by.format(rule=rule.pk if rule else ""),
        reason,
    )
    assert cells[2:4] == [row.decided_by or "—", row.reason or "—"]


def test_a_tool_name_and_a_user_name_with_a_hidden_character_show_it_as_an_escape(
    tool, known, decider
):
    arrive(known)
    Tool.objects.filter(pk=tool.pk).update(name="se" + chr(0x202E) + "arch")
    get_user_model().objects.filter(pk=known.pk).update(
        username="re" + chr(0x200B) + "q"
    )

    on_list = client_of(decider).get(reverse(LIST)).content.decode()
    on_history = history_of(decider, tool).content.decode()

    assert "docs/se\\u202earch" in on_list
    assert "docs/se\\u202earch" in on_history
    assert "re\\u200bq" in on_history
    assert chr(0x202E) not in on_list + on_history
    assert chr(0x200B) not in on_history


def test_the_history_has_one_hundred_rows_to_a_page(tool, known, decider):
    first = arrive(known)
    Call.objects.bulk_create(
        Call(
            agent=first.agent,
            requester=first.requester,
            tool=tool,
            tool_name="search",
            server_name="docs",
            session=first.session,
            origin_reference=f"old-{index}",
            fingerprint="f" * 64,
        )
        for index in range(100)
    )

    page_one = history_of(decider, tool).context["rows"]
    page_two = history_of(decider, tool, page=2).context["rows"]

    assert (len(page_one), len(page_two)) == (100, 1)
    assert page_two[0].call.pk == first.pk


def test_the_number_of_queries_does_not_grow_with_the_number_of_rows(
    tool, known, decider
):
    def count(name, *args):
        client = client_of(decider)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse(name, args=args))
        return len(queries)

    def add_calls():
        arrive(known)
        refused_by_a_person(known, tool, decider)
        accepted_by_a_person(known, tool, decider)

    add_calls()
    one = (count(LIST), count(HISTORY, tool.pk))
    second = reviewed_tool(server="docs", name="second")
    DecisionRight.objects.create(tool=second, group=decider.groups.get())
    for _ in range(3):
        add_calls()

    assert (count(LIST), count(HISTORY, tool.pk)) == one
