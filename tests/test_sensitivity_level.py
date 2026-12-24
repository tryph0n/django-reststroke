"""What an "ask" rule asks for: a sensitivity level (#668), several approvals (#674)."""

import re
from datetime import date

import pytest
from django.urls import reverse
from rules import (
    hidden_inputs,
    propose_and_activate,
    rule_form,
    rule_in_force,
    text_in_force,
    two_authors,
    unsaved_rule,
    waiting_text,
)
from tools import arrive, client_of, ready, search_tool, superuser

from reststroke.models import Call, Rule
from reststroke.rules.evaluation import (
    call_requirements,
    evaluate_rules,
    observed_rules,
)
from reststroke.statuses import CallStatus

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ASK = Rule.Effect.ASK
TODAY = date(2026, 7, 10)


def requirements(rules, arguments=None, tool_approvals=1):
    """Return ``call_requirements()``: level, its source, approvals, their source."""
    return call_requirements(
        rules, arguments or {}, TODAY, tool_approvals=tool_approvals
    )


@pytest.fixture
def tool():
    tool = search_tool()
    ready(tool)
    return tool


@pytest.mark.django_db
@pytest.mark.parametrize("name", ["level", "approvals_needed"])
def test_what_a_rule_asks_for_goes_through_the_form_the_activation_and_the_version(
    tool, name
):
    author, second = two_authors()
    client = client_of(author)
    other = client_of(second)
    client.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(tool, "ask", "query", **{name: 2}),
    )
    rule = Rule.objects.get()
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])

    sent = hidden_inputs(other.get(url).text)
    assert sent[name] == "2"
    assert other.post(url, sent).status_code == 302

    assert text_in_force(rule)[name] == 2
    client.post(
        reverse("admin:reststroke_rule_change", args=[rule.pk]),
        rule_form(None, "ask", "query", **{name: 3}),
    )
    assert text_in_force(rule)[name] == 2
    assert waiting_text(rule)[name] == 3


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("effect", "name", "value"),
    [
        pytest.param("accept", "level", 2, id="level-accept"),
        pytest.param("refuse", "level", 2, id="level-refuse"),
        pytest.param("ask", "level", -1, id="level-negative"),
        pytest.param("accept", "approvals_needed", 2, id="approvals-accept"),
        pytest.param("refuse", "approvals_needed", 2, id="approvals-refuse"),
        pytest.param("ask", "approvals_needed", 0, id="approvals-0"),
    ],
)
def test_the_rule_form_refuses_a_level_or_a_number_that_a_rule_cannot_have(
    tool, effect, name, value
):
    author, _ = two_authors()

    response = client_of(author).post(
        reverse("admin:reststroke_rule_add"),
        rule_form(tool, effect, "query", **{name: value}),
    )

    assert list(response.context["adminform"].form.errors) == [f"waiting_{name}"]
    assert Rule.objects.count() == 0


def test_the_level_is_the_highest_of_the_ask_rules_and_the_rule_is_the_first_of_it():
    rules = [
        unsaved_rule(ASK, pk=1, level=1),
        unsaved_rule(ASK, pk=2, level=3),
        unsaved_rule(ASK, pk=3, level=3),
        unsaved_rule(ASK, pk=4, level=2),
    ]

    assert requirements(rules) == (3, ("2", 1), 1, None)


@pytest.mark.parametrize(
    ("of_the_tool", "expected"),
    [
        pytest.param(1, (3, ("2", 1)), id="rule-above-the-tool"),
        pytest.param(3, (3, None), id="same-as-the-tool"),
    ],
)
def test_the_number_of_approvals_is_the_largest_of_the_tool_and_the_ask_rules(
    of_the_tool, expected
):
    rules = [
        unsaved_rule(ASK, pk=1, approvals_needed=2),
        unsaved_rule(ASK, pk=2, approvals_needed=3),
        unsaved_rule(ASK, pk=3, approvals_needed=3),
    ]

    assert requirements(rules, tool_approvals=of_the_tool) == (0, None, *expected)


def test_the_level_and_the_number_of_approvals_can_come_from_two_rules():
    rules = [
        unsaved_rule(ASK, pk=1, level=1, approvals_needed=2),
        unsaved_rule(ASK, pk=2, level=2),
    ]

    assert requirements(rules) == (2, ("2", 1), 2, ("1", 1))


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"effect": ASK, "mode": "observation"}, id="observed"),
        pytest.param({"effect": ASK, "end_date": date(2026, 7, 9)}, id="ended"),
        pytest.param({"effect": ASK, "argument": "q", "value": "y"}, id="no match"),
        pytest.param({"effect": ACCEPT}, id="accept"),
        pytest.param({"effect": REFUSE}, id="refuse"),
    ],
)
def test_a_rule_that_does_not_ask_here_gives_no_level_and_no_number(fields):
    rule = unsaved_rule(pk=1, **{"level": 2, "approvals_needed": 3, **fields})

    assert requirements([rule], {"q": "x"}) == (0, None, 1, None)


@pytest.mark.parametrize(
    ("fields", "arguments"),
    [
        pytest.param({"value": "x"}, {"q": "x"}, id="match"),
        pytest.param(
            {"comparison": Rule.Comparison.AT_MOST, "upper_bound": 10},
            {"q": "text"},
            id="failure",
        ),
        pytest.param({"value": "x"}, {}, id="missing"),
    ],
)
def test_an_ask_rule_that_matches_fails_or_misses_its_argument_gives_level_and_number(
    fields, arguments
):
    rule = unsaved_rule(ASK, pk=1, argument="q", level=2, approvals_needed=3, **fields)

    assert requirements([rule], arguments) == (2, ("1", 1), 3, ("1", 1))


@pytest.mark.parametrize(
    "asked", [{"level": 2}, {"approvals_needed": 2}], ids=["level", "approvals"]
)
def test_a_missing_argument_makes_the_call_wait_and_a_refuse_rule_still_refuses(asked):
    ask = unsaved_rule(ASK, pk=1, argument="amount", value="1", **asked)
    accept = unsaved_rule(ACCEPT, pk=2)
    refuse = unsaved_rule(REFUSE, pk=3)

    def outcome(rules):
        return evaluate_rules(
            rules,
            {},
            set(),
            TODAY,
            sends_data_out=False,
            to_review=False,
            approvals_needed=1,
        )

    assert outcome([ask, accept]) == (CallStatus.PENDING, ask, "")
    assert outcome([ask, accept, refuse]).status == CallStatus.REFUSED
    level_0 = unsaved_rule(ASK, pk=1, argument="amount", value="1")
    assert outcome([level_0, accept]).status == CallStatus.ACCEPTED


def test_a_rule_in_observation_records_what_a_missing_argument_would_give():
    rule = unsaved_rule(ASK, pk=1, argument="amount", level=2, mode="observation")
    level_0 = unsaved_rule(ASK, pk=2, argument="amount", mode="observation")

    observed = observed_rules(
        [rule, level_0],
        {},
        TODAY,
        sends_data_out=False,
        to_review=False,
        approvals_needed=1,
        above_rights=False,
        agent_without_right=False,
    )

    assert observed == [(rule, "observed_ask")]


@pytest.mark.django_db
def test_a_call_that_waits_stores_its_level_and_the_rule_that_gave_it(tool):
    first = rule_in_force(tool, ASK, level=1)
    second = rule_in_force(tool, ASK, level=2)

    call = arrive()

    assert call.status == CallStatus.PENDING
    assert (call.level, call.level_rule, call.level_rule_version) == (
        2,
        str(second.pk),
        1,
    )
    arrival = call.audit_entries.first()
    assert arrival.rule == str(first.pk)


@pytest.mark.django_db
def test_a_call_that_misses_the_argument_of_a_level_rule_waits_over_an_accept_rule(
    tool,
):
    rule_in_force(tool, ACCEPT)
    ask = rule_in_force(tool, ASK, argument="amount", value="1", level=2)

    call = arrive()

    assert call.status == CallStatus.PENDING
    assert (call.level, call.level_rule) == (2, str(ask.pk))


@pytest.mark.django_db
def test_a_call_with_no_level_rule_has_level_0_and_no_source(tool):
    rule_in_force(tool, ASK)

    call = arrive()

    assert (call.level, call.level_rule, call.level_rule_version) == (0, "", None)


@pytest.mark.django_db
def test_a_call_refused_before_the_rules_has_level_0_and_the_number_of_its_tool(tool):
    rule_in_force(tool, ASK, level=2, approvals_needed=3)
    tool.approvals_needed = 2
    tool.arguments = {"query": {"type": "string"}}
    tool.save()

    call = arrive()

    assert call.status == CallStatus.REFUSED
    assert (call.level, call.level_rule, call.level_rule_version) == (0, "", None)
    assert (call.approvals_needed, call.approvals_rule) == (2, "")


@pytest.mark.django_db
def test_the_fingerprint_does_not_change_with_the_sources_of_level_and_number(tool):
    call = arrive()
    plain = call.compute_fingerprint()

    call.level = 3
    call.level_rule = "7"
    call.level_rule_version = 2
    call.approvals_rule = "7"
    call.approvals_rule_version = 2

    assert call.compute_fingerprint() == plain


@pytest.mark.django_db
def test_the_admin_page_of_a_call_shows_its_level_and_its_source(tool, settings):
    settings.LANGUAGE_CODE = "en"
    rule = rule_in_force(tool, ASK, level=2)
    call = arrive()
    url = reverse("admin:reststroke_call_change", args=[call.pk])

    page = client_of(superuser("reader")).get(url)

    assert f"2 (rule {rule.pk}, version 1)" in page.content.decode()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("status", "shown", "approvals"),
    [
        pytest.param("pending", "3", "2", id="waiting-call-shows-the-level-now"),
        pytest.param(
            "refused", "0", "1 (the tool)", id="decided-call-keeps-the-arrival"
        ),
    ],
)
def test_the_admin_page_of_a_call_after_a_stricter_rule(
    tool, settings, status, shown, approvals
):
    settings.LANGUAGE_CODE = "en"
    call = arrive()
    rule = rule_in_force(tool, ASK, level=3, approvals_needed=2)
    Call.objects.filter(pk=call.pk).update(status=status)
    url = reverse("admin:reststroke_call_change", args=[call.pk])

    page = client_of(superuser("reader")).get(url).content.decode()

    assert f'<div class="readonly">{shown}' in page
    assert (f"{shown} (rule {rule.pk}, version 1)" in page) is (status == "pending")
    if status == "pending":
        approvals = f"{approvals} (rule {rule.pk}, version 1)"
    assert f"{approvals}</div>" in page


@pytest.mark.django_db
def test_the_admin_page_of_a_decided_call_shows_the_rule_of_its_number(tool, settings):
    settings.LANGUAGE_CODE = "en"
    rule = rule_in_force(tool, ASK, approvals_needed=2)
    call = arrive()
    Call.objects.filter(pk=call.pk).update(status="refused")
    url = reverse("admin:reststroke_call_change", args=[call.pk])

    page = client_of(superuser("reader")).get(url).content.decode()

    assert f'<div class="readonly">2 (rule {rule.pk}, version 1)</div>' in page


@pytest.mark.django_db
def test_the_observation_page_shows_the_level_and_the_number_of_an_ask_rule(
    tool, settings
):
    settings.LANGUAGE_CODE = "en"
    asking = rule_in_force(
        tool,
        ASK,
        argument="amount",
        level=2,
        approvals_needed=3,
        mode="observation",
    )
    accepting = rule_in_force(tool, ACCEPT, mode="observation")
    arrive()
    url = reverse("reststroke_inbox:tool_observation", args=[tool.pk])

    page = client_of(superuser("reader")).get(url)

    rows = re.findall(r"<tr>\s*(<td>.*?)</tr>", page.content.decode(), re.DOTALL)
    cells = [re.findall(r"<td>(.*?)</td>", row, re.DOTALL) for row in rows]
    assert sorted(
        (rule, level, number) for _, _, rule, _, level, number, _ in cells
    ) == [
        (f"rule {asking.pk}, version 1", "2", "3"),
        (f"rule {accepting.pk}, version 1", "", ""),
    ]


@pytest.mark.django_db
def test_the_level_of_a_stored_call_stays_when_the_rule_changes(tool):
    rule = rule_in_force(tool, ASK, level=1)
    call = arrive()

    propose_and_activate(rule, two_authors(), ASK, level=3)

    rule.refresh_from_db()
    assert rule.in_force.number == 2
    assert rule.in_force.level == 3
    stored = Call.objects.get(pk=call.pk)
    assert (stored.level, stored.level_rule, stored.level_rule_version) == (
        1,
        str(rule.pk),
        1,
    )
