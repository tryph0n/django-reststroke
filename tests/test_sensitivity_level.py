"""The sensitivity level of a rule and of a call (#668)."""

from datetime import date

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rules import check_waiting_text, rule_in_force, unsaved_rule
from tools import arrive, client_of, person, ready, search_tool, superuser

from reststroke.models import AuditEntry, Call, Rule, WaitingRuleText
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


def requirements(rules, arguments=None):
    """Return the level and the pk of the rule of ``call_requirements()``."""
    found = call_requirements(rules, {} if arguments is None else arguments, TODAY)
    return found.level, None if found.rule is None else found.rule.pk


@pytest.fixture
def tool():
    tool = search_tool()
    ready(tool)
    return tool


@pytest.mark.django_db
def test_the_rule_form_accepts_a_level_on_an_ask_rule(tool):
    check_waiting_text(tool, ASK, level=2)


@pytest.mark.django_db
@pytest.mark.parametrize(
    "effect, level",
    [
        pytest.param(ACCEPT, 2, id="accept"),
        pytest.param(REFUSE, 2, id="refuse"),
        pytest.param(ASK, -1, id="negative"),
    ],
)
def test_the_rule_form_refuses_a_level_that_a_rule_cannot_have(tool, effect, level):
    with pytest.raises(ValidationError) as error:
        check_waiting_text(tool, effect, level=level)

    assert set(error.value.message_dict) == {"level"}


@pytest.mark.django_db
def test_a_personal_rule_cannot_have_a_level(tool):
    rule = Rule(tool=tool, person=person("covered"))
    text = WaitingRuleText(rule=rule, effect=ACCEPT, level=2)

    with pytest.raises(ValidationError) as error:
        text.clean()

    assert set(error.value.message_dict) == {"level"}


def test_the_level_is_the_highest_of_the_ask_rules_and_the_rule_is_the_first_of_it():
    rules = [
        unsaved_rule(ASK, pk=1, level=1),
        unsaved_rule(ASK, pk=2, level=3),
        unsaved_rule(ASK, pk=3, level=3),
        unsaved_rule(ASK, pk=4, level=2),
    ]

    assert requirements(rules) == (3, 2)


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"effect": ASK, "level": 0}, id="level 0"),
        pytest.param({"effect": ASK, "level": 2, "mode": "observation"}, id="observed"),
        pytest.param(
            {"effect": ASK, "level": 2, "end_date": date(2026, 7, 9)}, id="ended"
        ),
        pytest.param(
            {"effect": ASK, "level": 2, "start_date": date(2026, 7, 11)}, id="not yet"
        ),
        pytest.param(
            {"effect": ASK, "level": 2, "argument": "q", "value": "y"}, id="no match"
        ),
        pytest.param({"effect": ACCEPT, "level": 2}, id="accept"),
        pytest.param({"effect": REFUSE, "level": 2}, id="refuse"),
    ],
)
def test_a_rule_that_does_not_ask_here_gives_no_level(fields):
    assert requirements([unsaved_rule(pk=1, **fields)], {"q": "x"}) == (0, None)


@pytest.mark.parametrize(
    ("fields", "arguments", "expected"),
    [
        pytest.param({"argument": "q", "value": "x"}, {"q": "x"}, (2, 1), id="match"),
        pytest.param(
            {
                "argument": "q",
                "comparison": Rule.Comparison.AT_MOST,
                "upper_bound": 10,
            },
            {"q": "text"},
            (2, 1),
            id="failure",
        ),
        pytest.param({"argument": "q", "value": "x"}, {}, (2, 1), id="missing"),
        pytest.param({"argument": "q", "level": 0}, {}, (0, None), id="missing, 0"),
    ],
)
def test_an_ask_rule_that_matches_fails_or_misses_its_argument_gives_its_level(
    fields, arguments, expected
):
    rule = unsaved_rule(ASK, pk=1, **{"level": 2, **fields})

    assert requirements([rule], arguments) == expected


def test_a_missing_argument_makes_the_call_wait_and_a_refuse_rule_still_refuses():
    ask = unsaved_rule(ASK, pk=1, argument="amount", value="1", level=2)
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

    assert observed_rules([rule, level_0], {}, TODAY) == [(rule, "observed_ask")]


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
def test_a_call_refused_before_the_rules_has_level_0(tool):
    rule_in_force(tool, ASK, level=2)
    tool.arguments = {"query": {"type": "string"}}
    tool.save()

    call = arrive()

    assert call.status == CallStatus.REFUSED
    assert (call.level, call.level_rule, call.level_rule_version) == (0, "", None)


@pytest.mark.django_db
def test_the_fingerprint_of_a_call_does_not_change_with_its_level(tool):
    call = arrive()
    plain = call.compute_fingerprint()

    call.level = 3
    call.level_rule = "7"
    call.level_rule_version = 2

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
def test_the_observation_page_shows_the_level_of_an_ask_rule_with_a_fixed_number_of_queries(
    tool, settings
):
    settings.LANGUAGE_CODE = "en"
    asking = rule_in_force(tool, ASK, argument="amount", level=2, mode="observation")
    accepting = rule_in_force(tool, ACCEPT, mode="observation")
    call = arrive()
    url = reverse("reststroke_inbox:tool_observation", args=[tool.pk])
    reader = superuser("reader")

    def count():
        with CaptureQueriesContext(connection) as queries:
            client_of(reader).get(url)
        return len(queries)

    page = client_of(reader).get(url)
    one = count()
    others = [rule_in_force(tool, ASK, level=3, mode="observation") for _ in range(20)]
    AuditEntry.objects.bulk_create(
        AuditEntry(
            call=call,
            requester=call.requester,
            reason_code="observed_ask",
            rule=str(other.pk),
            rule_version=1,
            old_status=call.status,
            new_status=call.status,
        )
        for other in others
    )

    assert {row.entry.rule: row.level for row in page.context["rows"]} == {
        str(asking.pk): 2,
        str(accepting.pk): None,
    }
    assert Call.objects.get(pk=call.pk).level == 0
    assert count() == one
