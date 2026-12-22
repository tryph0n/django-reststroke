from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from proposal_calls import START, decided_call, known
from tools import (
    allow_decisions,
    client_of,
    person,
    reviewed_tool,
    search_tool,
    superuser,
)

from reststroke.models import RuleRight
from reststroke.pages.inbox import ROWS_PER_PAGE
from reststroke.pages.tool_history import CALLS_SHOWN

pytestmark = pytest.mark.django_db

PROPOSALS = "reststroke_inbox:tool_proposals"
LIST = "reststroke_inbox:history"


@pytest.fixture
def tool():
    return search_tool()


def reader(tool, name="reader", decide=True, write=True, level=0):
    user = person(name)
    if decide:
        allow_decisions(user, tool, level)
    if write:
        group = Group.objects.create(name=f"{name}-writers")
        RuleRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    return user


def page_of(user, tool, **query):
    return client_of(user).get(reverse(PROPOSALS, args=[tool.pk]), query)


def test_the_page_shows_each_proposal_with_its_calls_and_its_warning(tool, settings):
    settings.LANGUAGE_CODE = "en"
    first = decided_call(tool, {"lang": "fr", "q": "été"}, "accept", minutes=0)
    second = decided_call(tool, {"lang": "en", "q": "été"}, "accept", minutes=10)

    page = page_of(reader(tool), tool)
    html = page.content.decode()

    assert page.status_code == 200
    rows = {(r.effect, r.argument, r.value): r for r in page.context["rows"]}
    assert set(rows) == {
        ("Accept", "", ""),
        ("Accept", "q", "été"),
    }
    on_text = rows[("Accept", "q", "été")]
    assert (on_text.total, on_text.varied) == (2, "lang")
    assert [(c.number, c.decided_at) for c in on_text.calls] == [
        (second.pk, START + timedelta(minutes=11)),
        (first.pk, START + timedelta(minutes=1)),
    ]
    assert "11:11 a.m." in html
    assert "11:01 a.m." in html
    assert '<h2 id="proposal-1">Accept: ' in html
    assert f'href="{reverse("reststroke_inbox:decision", args=[second.pk])}"' in html
    assert (
        "every value of the other arguments. These differed among the calls: lang"
        in html
    )
    assert "this rule would accept every call to the tool" in html
    assert html.count("Warning:") == 2


def test_a_refuse_proposal_has_no_warning(tool, settings):
    settings.LANGUAGE_CODE = "en"
    for minutes in (0, 10):
        decided_call(tool, {"q": "a"}, "refuse", minutes=minutes)

    html = page_of(reader(tool), tool).content.decode()

    assert "Refuse: every call" in html
    assert "Warning:" not in html


def test_a_tool_with_no_proposal_says_so(tool, settings):
    settings.LANGUAGE_CODE = "en"

    html = page_of(reader(tool), tool).content.decode()

    assert "No proposal for this tool now." in html


def test_the_effect_and_the_sentence_of_a_proposal_are_in_french(tool, settings):
    settings.LANGUAGE_CODE = "fr"
    for minutes in (0, 10):
        decided_call(tool, {"q": "a"}, "refuse", minutes=minutes)

    html = page_of(reader(tool), tool).content.decode()

    assert "Refuser : tous les appels" in html


def test_the_page_names_no_requester_and_no_person_who_decided(tool):
    for minutes in (0, 10):
        decided_call(
            tool,
            {"q": "a"},
            "accept",
            by=known("alice-decider"),
            minutes=minutes,
            requester=known("bob-requester"),
        )
    page = page_of(reader(tool), tool)
    html = page.content.decode()

    assert len(page.context["rows"]) == 2
    assert "alice-decider" not in html
    assert "bob-requester" not in html


def test_only_a_person_with_both_rights_opens_the_page_and_the_list_links_to_it(tool):
    other = reviewed_tool(server="docs", name="other")
    both = reader(tool, "both")
    decide_only = reader(tool, "decide-only", write=False)
    write_only = reader(tool, "write-only", decide=False)
    url = reverse(PROPOSALS, args=[tool.pk])

    statuses = {
        name: page_of(user, tool).status_code
        for name, user in (
            ("both", both),
            ("decide", decide_only),
            ("write", write_only),
        )
    }
    missing = client_of(both).get(reverse(PROPOSALS, args=[other.pk + 1000]))
    links = {
        name: [
            row.proposals_url
            for row in client_of(user).get(reverse(LIST)).context["rows"]
        ]
        for name, user in (
            ("both", both),
            ("decide", decide_only),
            ("write", write_only),
        )
    }

    assert statuses == {"both": 200, "decide": 404, "write": 404}
    assert missing.status_code == 404
    assert links == {"both": [url], "decide": [""], "write": [""]}


def test_a_proposal_shows_its_newest_calls_and_the_total_and_the_queries_stay_fixed(
    tool, settings
):
    settings.LANGUAGE_CODE = "en"
    user = reader(tool)

    def count():
        client = client_of(user)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse(PROPOSALS, args=[tool.pk]))
        return len(queries)

    for minutes in range(2):
        decided_call(tool, {"q": "a"}, "refuse", minutes=minutes * 10)
    one = count()
    for minutes in range(2, CALLS_SHOWN + 5):
        decided_call(tool, {"q": "b"}, "refuse", minutes=minutes * 10)

    page = page_of(user, tool)
    every = next(
        row
        for row in page.context["rows"]
        if row.effect == "Refuse" and not row.argument
    )

    assert (every.total, len(every.calls)) == (CALLS_SHOWN + 5, CALLS_SHOWN)
    assert f"(the {CALLS_SHOWN} newest are shown)" in page.content.decode()
    assert count() == one


def test_the_page_has_one_hundred_proposals_to_a_page(tool):
    for index in range(ROWS_PER_PAGE + 1):
        for minutes in (0, 10):
            decided_call(tool, {"q": f"v{index}"}, "refuse", minutes=minutes)
    user = reader(tool)

    one = page_of(user, tool).context["rows"]
    two = page_of(user, tool, page=2).context["rows"]

    assert (len(one), len(two)) == (ROWS_PER_PAGE, 2)


@pytest.mark.parametrize(
    ("make_reader", "shown"),
    [
        pytest.param(lambda tool: reader(tool), False, id="right of level 0"),
        pytest.param(lambda tool: reader(tool, level=2), True, id="right of level 2"),
        pytest.param(lambda tool: superuser("root"), True, id="superuser"),
    ],
)
def test_a_reader_whose_right_is_below_a_call_read_sees_one_sentence_and_no_proposal(
    tool, settings, make_reader, shown
):
    settings.LANGUAGE_CODE = "en"
    for minutes in (0, 10):
        decided_call(tool, {"q": "X"}, "refuse", minutes=minutes)
    decided_call(tool, {"q": "X"}, "refuse", minutes=20, level=2)

    page = page_of(make_reader(tool), tool)
    html = page.content.decode()

    assert page.status_code == 200
    assert (len(page.context["rows"]) > 0) is shown
    assert ("above your sensitivity level" in html) is not shown
    assert ("Refuse: " in html) is shown
