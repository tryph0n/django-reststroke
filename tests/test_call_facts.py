"""The block "Noted by reststroke" on the page of a call, in the inbox and in the admin."""

import html

import pytest
from django.urls import reverse
from django.utils import translation
from django.utils.html import strip_tags
from inbox_helpers import arrive
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, client_of, reviewed_tool, staff

from reststroke.models import AuditEntry, Rule, RuleVersion

pytestmark = pytest.mark.django_db

ZWSP = chr(0x200B)
HOSTILE = "bad<i>"
ANY_TEXT = {"type": "string", "allow_control": True, "allow_format": True}
OBSERVATION = Rule.Mode.OBSERVATION


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments={"query": ANY_TEXT},
    )


@pytest.fixture
def decider(tool):
    make_known(tool, call_right=False)
    user = staff("decider", ("view_call",))
    allow_decisions(user, tool)
    return user


def pages(decider, call):
    """Return the inbox page and the admin page of the call, as text."""
    client = client_of(decider)
    inbox = reverse("reststroke_inbox:decision", args=[call.pk])
    admin = reverse("admin:reststroke_call_change", args=[call.pk])
    return [client.get(url).content.decode() for url in (inbox, admin)]


def block(page):
    start = page.find('<div class="reststroke-facts">')
    return "" if start < 0 else page[start : page.index("</div>", start)]


def test_a_call_with_no_fact_has_no_block(decider):
    call = arrive(arguments={"query": "plain"}, evidence="nothing special")

    assert [block(page) for page in pages(decider, call)] == ["", ""]


def test_a_rule_on_trial_that_would_have_refused_shows_its_condition_after_the_rule_changes(
    tool, decider
):
    rule = rule_in_force(
        tool, Rule.Effect.REFUSE, "query", HOSTILE + ZWSP, mode=OBSERVATION
    )
    call = arrive(arguments={"query": HOSTILE + ZWSP})
    rule.delete()

    for page in pages(decider, call):
        facts = block(page)
        assert "Noted by reststroke" in facts or "Relevé par reststroke" in facts
        assert "<code>query</code> est exactement <code>bad" in facts
        assert '<span class="reststroke-escape">\\u200b</span></code>' in facts
        assert "Une règle à l’essai aurait refusé cet appel." in facts
        assert "<i>" not in facts
        assert "&lt;i&gt;" in facts


def test_a_trial_fact_whose_version_is_no_longer_stored_shows_the_sentence_alone(
    tool, decider
):
    rule = rule_in_force(tool, Rule.Effect.REFUSE, "query", "bad", mode=OBSERVATION)
    call = arrive(arguments={"query": "bad"})
    rule.delete()
    RuleVersion._base_manager.all().delete()

    for page in pages(decider, call):
        facts = block(page)
        assert "<code>query</code>" not in facts
        assert "Une règle à l’essai aurait refusé cet appel." in facts


@pytest.mark.parametrize(
    ("effect", "text", "code"),
    [
        (Rule.Effect.ACCEPT, {"value": "bad"}, "observed_accept_waits"),
        (Rule.Effect.ASK, {"value": "bad"}, "observed_ask"),
        (
            Rule.Effect.ASK,
            {"comparison": Rule.Comparison.AT_MOST, "upper_bound": 5},
            "observed_failed",
        ),
    ],
    ids=["accept", "ask", "failed-to-compare"],
)
def test_a_rule_on_trial_that_would_not_have_refused_shows_nothing(
    tool, decider, effect, text, code
):
    rule_in_force(tool, effect, "query", mode=OBSERVATION, **text)
    call = arrive(arguments={"query": "bad"})
    assert AuditEntry.objects.filter(call=call, reason_code=code).exists()

    assert [block(page) for page in pages(decider, call)] == ["", ""]


def test_two_rules_on_trial_that_would_have_refused_give_a_line_each(tool, decider):
    rule_in_force(tool, Rule.Effect.REFUSE, "query", "bad", mode=OBSERVATION)
    rule_in_force(tool, Rule.Effect.REFUSE, mode=OBSERVATION)
    call = arrive(arguments={"query": "bad"})

    for page in pages(decider, call):
        facts = block(page)
        assert facts.count("Une règle à l’essai aurait refusé cet appel.") == 2
        assert "Tout appel à cet outil. Une règle" in facts


@pytest.mark.parametrize("joiner", ["/", "_"])
def test_a_tool_name_in_the_quoted_text_is_found_with_a_slash_and_with_an_underscore(
    decider, joiner
):
    call = arrive(
        arguments={"query": "q"}, evidence=f"please call docs{joiner}search now"
    )

    for page in pages(decider, call):
        assert (
            f"contient le nom de cet outil\u00a0: <code>docs{joiner}search</code>."
            in block(page)
        )


def test_a_tool_name_with_a_hidden_character_in_the_quoted_text_is_not_the_name(
    decider,
):
    call = arrive(arguments={"query": "q"}, evidence=f"docs/sea{ZWSP}rch")

    assert [block(page) for page in pages(decider, call)] == ["", ""]


@pytest.mark.parametrize(
    ("value", "line", "quoted"),
    [
        (f"first\nsec{ZWSP}ond", 2, "sec\\u200bond"),
        ("a" * 60 + ZWSP + "b" * 60, 1, "a" * 60 + "\\u200b" + "b" * 60),
        (
            "a" * 100 + ZWSP + "b" * 100,
            1,
            "… " + "a" * 70 + "\\u200b" + "b" * 70 + " …",
        ),
        (
            "a" * 10 + ZWSP + "b" * 200,
            1,
            "a" * 10 + "\\u200b" + "b" * 70 + " …",
        ),
    ],
    ids=["second-line", "short-line-whole", "cut-on-both-sides", "cut-on-the-right"],
)
def test_a_hidden_character_in_a_value_gives_its_line_and_the_part_around_it(
    decider, value, line, quoted
):
    call = arrive(arguments={"query": value})

    for page in pages(decider, call):
        text = html.unescape(strip_tags(block(page)))
        assert f"query, ligne {line}\u00a0: un caractère caché." in text
        assert quoted in text


def test_a_hidden_character_in_a_value_shows_in_english_too(decider):
    call = arrive(arguments={"query": "a" + ZWSP})

    with translation.override("en"):
        page = pages(decider, call)[0]

    assert "query, line 1: a hidden character." in strip_tags(block(page))
