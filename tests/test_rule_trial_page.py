"""The page of a rule on trial, its sentences, and its lines on the page of a tool."""

import re
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation
from inbox_calls import accepted_by
from inbox_helpers import arrive
from requesters import make_known
from rules import propose_and_activate, rule_in_force, two_authors, waiting_rule
from tools import (
    allow_decisions,
    client_of,
    person,
    reviewed_tool,
    search_tool,
    staff,
)

from reststroke.calls import rule_trials
from reststroke.calls.decisions import decide
from reststroke.calls.rule_trials import TrialCounts
from reststroke.models import Decision, Rule, RuleVersion
from reststroke.models.base import _allow_purge
from reststroke.pages.decision_view import time_text
from reststroke.pages.rule_trial_text import (
    alone_text,
    count_sentences,
    rule_sentence,
)
from reststroke.rules.evaluation import OBSERVED_ACCEPT_WAITS
from reststroke.rules.personal import make_personal_rule
from reststroke.utils.days import day_of

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ASK = Rule.Effect.ASK
OBSERVATION = Rule.Mode.OBSERVATION
DAY = timedelta(days=1)


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool)


@pytest.fixture
def writer(tool):
    """A person who writes the rules of the tool and decides none of its calls."""
    return staff("writer", (), right_on=tool)


def counts(total=5, matched=0, **others):
    return TrialCounts(
        total=total,
        matched=matched,
        **{
            "decided": 0,
            "opposite": 0,
            "waits": 0,
            "waits_opposite": 0,
            "failed": 0,
            **others,
        },
    )


def said(parts):
    return "".join(part.text for part in parts)


def version_of(effect, **text):
    return RuleVersion(rule="1", number=1, effect=effect, **text)


def trial_url(version):
    return reverse("reststroke_inbox:rule_trial", args=[version.pk])


def on_trial(tool, effect=REFUSE, **text):
    return rule_in_force(tool, effect, mode=OBSERVATION, **text).in_force


@pytest.mark.parametrize(
    ("effect", "text", "sentence"),
    [
        (ACCEPT, {}, "Accept search/query"),
        (
            REFUSE,
            {"argument": "q", "value": "a"},
            "Refuse search/query when q is exactly a",
        ),
        (ASK, {}, "Ask a person before search/query"),
        (ASK, {"approvals_needed": 3}, "Ask 3 persons before search/query"),
    ],
)
def test_the_rule_is_one_sentence_with_its_condition(effect, text, sentence):
    parts = rule_sentence("search/query", version_of(effect, **text), False)

    expected = sentence + (", for all calls" if "argument" not in text else "")
    assert said(parts) == expected


@pytest.mark.parametrize(
    ("argument", "personal", "scope"),
    [
        ("", False, ", for all calls"),
        ("", True, ", only for the calls of one person"),
        ("", None, ""),
        ("q", True, ", only for the calls of one person"),
        ("q", None, ""),
    ],
)
def test_a_personal_rule_never_says_for_all_calls_and_an_unknown_one_gives_no_scope(
    argument, personal, scope
):
    version = version_of(ACCEPT, argument=argument, value="a")

    assert said(rule_sentence("t", version, personal)).endswith(scope)
    assert (", for all calls" in said(rule_sentence("t", version, personal))) == (
        scope == ", for all calls"
    )


@pytest.mark.parametrize(
    ("effect", "text", "found", "sentences"),
    [
        pytest.param(
            REFUSE,
            {},
            counts(total=0),
            ["It has matched no call yet."],
            id="no call",
        ),
        pytest.param(
            REFUSE,
            {},
            counts(total=1, matched=1, decided=1, opposite=1),
            [
                "It would have refused 1 of 1 call.",
                "A person accepted 1 of the 1 that a person already decided.",
            ],
            id="refuse, one call",
        ),
        pytest.param(
            REFUSE,
            {},
            counts(total=7, matched=3),
            ["It would have refused 3 of 7 calls."],
            id="refuse, none decided",
        ),
        pytest.param(
            REFUSE,
            {},
            counts(total=190000, matched=1500, decided=1200, opposite=1000),
            [
                "It would have refused 1,500 of 190,000 calls.",
                "A person accepted 1,000 of the 1,200 that a person already decided.",
            ],
            id="refuse, numbers of a thousand and more",
        ),
        pytest.param(
            REFUSE,
            {},
            counts(total=None, matched=1),
            ["It would have refused 1 call."],
            id="refuse, total not known",
        ),
        pytest.param(
            ACCEPT,
            {"daily_budget": 10},
            counts(
                total=9, matched=4, decided=2, opposite=1, waits=1, waits_opposite=1
            ),
            [
                "On its own, it would have accepted 4 of 9 calls.",
                "A person refused 1 of the 2 that a person already decided.",
                "Its daily budget is not counted.",
                (
                    "For 1 other, on its own, it would have left the decision to a "
                    "person, because of the tool, the requester or the agent."
                ),
                "A person refused 1 of them.",
            ],
            id="accept with everything",
        ),
        pytest.param(
            ASK,
            {},
            counts(total=6, matched=2, decided=2),
            ["On its own, it would have asked for a person on 2 of 6 calls."],
            id="ask one",
        ),
        pytest.param(
            ASK,
            {"approvals_needed": 2},
            counts(total=6, matched=2),
            ["On its own, it would have asked for 2 persons on 2 of 6 calls."],
            id="ask several",
        ),
        pytest.param(
            ACCEPT,
            {"argument": "amount"},
            counts(total=6, matched=0, failed=2),
            [
                "On its own, it would have accepted 0 of 6 calls.",
                (
                    "On 2 calls, it could not compare amount: on its own, it would "
                    "have left them to a person."
                ),
            ],
            id="failed",
        ),
    ],
)
def test_each_sentence_of_the_numbers_shows_in_its_case_only(
    effect, text, found, sentences
):
    lines = count_sentences(version_of(effect, **text), found)

    assert [said(line) for line in lines] == sentences


def test_the_failed_argument_is_marked_as_a_value():
    [_, failed] = count_sentences(
        version_of(ACCEPT, argument="amount"), counts(failed=1)
    )

    assert [part.text for part in failed if part.is_value] == ["amount"]


def test_on_the_page_of_a_tool_the_subject_is_a_rule_on_trial():
    [first] = count_sentences(
        version_of(ACCEPT), counts(total=4, matched=1), pronoun=False
    )[:1]

    assert (
        said(first) == "On its own, a rule on trial would have accepted 1 of 4 calls."
    )


def test_the_french_sentences_agree_with_the_number_of_matched_calls():
    with translation.override("fr"):
        [one] = count_sentences(version_of(REFUSE), counts(total=3, matched=1))[:1]
        [two] = count_sentences(version_of(ACCEPT), counts(total=3, matched=2))[:1]

    assert said(one) == "Elle aurait refusé 1 appel sur 3."
    assert said(two) == "À elle seule, elle aurait accepté 2 appels sur 3."


@pytest.mark.parametrize(
    ("code", "text", "expected"),
    [
        ("observed_refuse", {}, "Refused"),
        ("observed_accept", {}, "Accepted"),
        (OBSERVED_ACCEPT_WAITS, {}, "Accepted, but a person would still have decided"),
        ("observed_failed", {}, "Cannot compare: a person decides"),
        ("observed_ask", {}, "A person decides"),
        ("observed_ask", {"level": 2}, "A person decides, level 2"),
        ("observed_ask", {"approvals_needed": 3}, "3 persons decide"),
        (
            "observed_ask",
            {"approvals_needed": 3, "level": 2},
            "3 persons decide, level 2",
        ),
    ],
)
def test_the_column_of_the_rule_alone_says_what_it_would_have_done(
    code, text, expected
):
    assert alone_text(code, version_of(ASK, **text)) == expected


def refused_by(user, call):
    decide(
        call,
        user,
        Decision.Outcome.REFUSED,
        fingerprint=call.fingerprint,
        reason_code="against_policy",
    )
    return call


def test_a_writer_reads_the_rule_its_numbers_and_the_opposite_call_first(
    tool, known, writer
):
    version = on_trial(tool, ACCEPT)
    decider = person("decider", tool)
    kept, refused = arrive(), arrive()
    accepted_by(kept, decider)
    refused_by(decider, refused)
    arrive()

    page = client_of(writer).get(trial_url(version))

    html = page.content.decode()
    assert page.status_code == 200
    assert "for all calls" in html
    assert "On its own, it would have accepted 3 of 3 calls." in html
    assert "A person refused 1 of the 2 that a person already decided." in html
    assert "Refused by a person, the opposite of the rule" in html
    assert "Not decided yet" in html
    assert next(row.row.call.pk for row in page.context["rows"]) == refused.pk
    assert "/calls/" not in html
    assert known.get_username() not in html


def test_a_trial_that_matched_no_call_says_it_once(tool, known, writer):
    version = on_trial(tool)

    html = client_of(writer).get(trial_url(version)).content.decode()

    assert "It has matched no call yet." in html
    assert "No call to show yet." not in html


def test_the_browser_title_of_a_rule_on_trial_names_its_tool(tool, writer):
    other = reviewed_tool(
        server="docs", name="lookup", sends_data_out=False, arguments=tool.arguments
    )
    other_writer = staff("other_writer", (), right_on=other)
    titles = []
    for user, trial_tool in ((writer, tool), (other_writer, other)):
        html = client_of(user).get(trial_url(on_trial(trial_tool))).content.decode()
        titles.append(re.search(r"<title>(.*?)</title>", html).group(1))

    assert titles[0] != titles[1]
    assert "search" in titles[0]
    assert "lookup" in titles[1]


@pytest.mark.parametrize("deleted", [False, True])
def test_a_personal_rule_on_trial_says_so_without_naming_the_person(
    tool, known, writer, deleted
):
    rule = make_personal_rule(known, tool)
    propose_and_activate(rule, two_authors(), ACCEPT, mode=OBSERVATION)
    version = RuleVersion.objects.get(rule=str(rule.pk))
    arrive()
    if deleted:
        Rule.objects.get().delete()

    html = client_of(writer).get(trial_url(version)).content.decode()

    assert "only for the calls of one person" in html
    assert "for all calls" not in html
    assert "The total counts the calls of every person" in html
    assert known.get_username() not in html


def test_a_personal_rule_with_no_total_does_not_say_what_the_total_counts(
    tool, known, writer
):
    people = two_authors()
    rule = make_personal_rule(known, tool)
    propose_and_activate(rule, people, ACCEPT, mode=OBSERVATION)
    arrive()
    propose_and_activate(rule, people, REFUSE)
    propose_and_activate(rule, people, ASK)
    one, two = RuleVersion.objects.filter(rule=str(rule.pk)).order_by("number")[:2]
    with _allow_purge():
        RuleVersion.objects.filter(pk=two.pk).delete()

    html = client_of(writer).get(trial_url(one)).content.decode()

    assert "only for the calls of one person" in html
    assert "The total counts the calls of every person" not in html
    assert "is not known: the record of its end is gone" in html


@pytest.mark.parametrize(
    ("end", "dates", "days_later", "says", "does_not_say"),
    [
        ("active", {}, 0, "On trial since ", "On trial from"),
        ("replaced", {}, 0, "On trial from ", "On trial since"),
        ("purged", {}, 0, "This trial has ended.", "On trial from"),
        ("deleted", {}, 0, "On trial from ", "On trial since"),
        ("active", {"end_date": "today"}, 2, "On trial from ", "On trial since"),
        ("replaced", {"end_date": "today"}, 0, "On trial from ", "On trial since"),
        ("late", {"end_date": "today"}, 3, "On trial from ", "On trial since"),
        ("active", {"start_date": "later"}, 0, "On trial from ", "On trial since"),
        ("replaced", {"start_date": "later"}, 0, "This trial has ended.", "On trial"),
    ],
    ids=[
        "running",
        "replaced",
        "end unknown",
        "deleted",
        "end date passed",
        "replaced before the end date",
        "replaced after the end date",
        "not begun",
        "replaced before its start",
    ],
)
def test_the_page_of_an_ended_trial_says_when_it_ended_and_offers_no_activation(
    tool, known, writer, monkeypatch, end, dates, days_later, says, does_not_say
):
    today = day_of(timezone.now())
    dates = {
        name: today + (2 * DAY if day == "later" else timedelta())
        for name, day in dates.items()
    }
    people = two_authors()
    rule = waiting_rule(tool, people[0])
    propose_and_activate(rule, people, REFUSE, mode=OBSERVATION, **dates)
    arrive()
    if end == "late":
        RuleVersion.objects.create(
            rule=str(rule.pk),
            number=2,
            effect=ASK,
            author=people[0],
            created_at=timezone.now() + 2 * DAY,
        )
    elif end != "active":
        propose_and_activate(rule, people, ASK)
    one, *others = RuleVersion.objects.filter(rule=str(rule.pk)).order_by("number")
    if end in ("purged", "deleted"):
        Rule.objects.get().delete()
    if end == "purged":
        with _allow_purge():
            RuleVersion.objects.exclude(pk=one.pk).delete()
    real_now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: real_now + days_later * DAY)

    html = client_of(writer).get(trial_url(one)).content.decode()

    assert says in html
    assert does_not_say not in html
    assert ("A person makes it active in the admin." in html) == (
        end == "active" and days_later == 0
    )
    if days_later:
        assert "11:59 p.m." in html
    if end == "replaced" and "end_date" in dates:
        assert f"to {time_text(others[0].created_at)}" in html
    if end == "late":
        assert time_text(others[0].created_at) not in html


def test_a_writer_reads_neither_the_decider_nor_the_reason_of_a_call_they_may_not_open(
    tool, known, writer
):
    version = on_trial(tool, ACCEPT)
    decider = person("deciderperson", tool)
    refused_by(decider, arrive())

    html = client_of(writer).get(trial_url(version)).content.decode()

    assert "Refused by a person, the opposite of the rule" in html
    assert "deciderperson" not in html
    assert "Asked for, but not allowed here" not in html


@pytest.fixture
def too_many_groups(tool, known, monkeypatch):
    """A tool whose calls a person who only decides reads with no numbers."""
    monkeypatch.setattr(rule_trials, "_MOST_GROUPS", 1)
    version = on_trial(tool)
    rule_in_force(tool, ASK, argument="query", value="high", level=2)
    arrive(arguments={"query": "low"})
    arrive(arguments={"query": "high"})
    return version


def test_a_page_with_no_numbers_says_what_the_table_looked_at(tool, too_many_groups):
    reader = person("reader", tool)

    html = client_of(reader).get(trial_url(too_many_groups)).content.decode()

    assert "reststroke looked only at the newest 5,000 calls to this tool" in html


def test_the_line_of_a_rule_with_no_numbers_says_it_is_on_trial(tool, too_many_groups):
    reader = person("reader", tool)

    html = (
        client_of(reader)
        .get(reverse("reststroke_inbox:follow_up_tool", args=[tool.pk]))
        .content.decode()
    )

    assert "A rule on trial: its numbers are not given" in html


def test_a_deleted_rule_still_has_its_page(tool, known, writer):
    version = on_trial(tool)
    arrive()
    Rule.objects.get().delete()

    page = client_of(writer).get(trial_url(version))

    assert page.status_code == 200
    assert "It would have refused 1 of 1 call." in page.content.decode()


def test_a_person_who_only_decides_reads_only_the_calls_that_they_may_open(tool, known):
    version = on_trial(tool)
    rule_in_force(tool, ASK, argument="query", value="high", level=2)
    low = arrive(arguments={"query": "low"})
    arrive(arguments={"query": "high"})
    reader = person("reader")
    allow_decisions(reader, tool, 1)

    page = client_of(reader).get(trial_url(version))

    html = page.content.decode()
    assert "It would have refused 1 of 1 call." in html
    assert "The numbers and the table hold only the calls that you may open." in html
    assert [row.row.call.pk for row in page.context["rows"]] == [low.pk]
    assert f'href="{reverse("reststroke_inbox:decision", args=[low.pk])}"' in html


@pytest.mark.parametrize("who", ["nobody", "viewer"])
def test_a_person_with_neither_right_gets_the_not_found_page(tool, known, who):
    version = on_trial(tool)
    arrive()
    reader = (
        person("nobody")
        if who == "nobody"
        else staff("viewer", ("view_call", "view_rule"))
    )

    page = client_of(reader).get(trial_url(version))

    assert page.status_code == 404


def test_the_old_address_of_the_rules_on_trial_leads_to_the_page_of_the_tool(tool):
    old = reverse("reststroke_inbox:tool_observation", args=[tool.pk])

    response = client_of(person("anyone")).get(old)

    assert response.status_code == 301
    assert response.url == reverse("reststroke_inbox:follow_up_tool", args=[tool.pk])


def test_the_page_of_a_tool_links_each_rule_on_trial_by_its_sentence(tool, known):
    every_call = on_trial(tool)
    rule = make_personal_rule(known, tool)
    propose_and_activate(rule, two_authors(), ACCEPT, mode=OBSERVATION)
    personal = RuleVersion.objects.get(rule=str(rule.pk))
    one_value = on_trial(tool, argument="query", value="high")
    arrive()
    reader = person("reader", tool)

    page = client_of(reader).get(
        reverse("reststroke_inbox:follow_up_tool", args=[tool.pk])
    )

    html = re.sub(r"</?code>", "", page.content.decode())
    assert "A rule on trial would have refused 1 of 1 call." in html
    for version, sentence in (
        (every_call, "Refuse docs/search, for all calls"),
        (personal, "Accept docs/search, only for the calls of one person"),
        (one_value, "Refuse docs/search when query is exactly high"),
    ):
        assert f'<a href="{trial_url(version)}">{sentence}</a>' in html


def test_the_page_makes_the_same_queries_for_one_call_and_for_many(tool, known, writer):
    version = on_trial(tool, ACCEPT)
    decider = person("decider", tool)

    def queries():
        client = client_of(writer)
        with CaptureQueriesContext(connection) as captured:
            client.get(trial_url(version))
        return len(captured)

    accepted_by(arrive(), decider)
    one = queries()
    for _ in range(4):
        accepted_by(arrive(), decider)
        refused_by(decider, arrive())

    assert queries() == one
