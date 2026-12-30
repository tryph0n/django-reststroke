"""Who may decide a call follows its sensitivity level."""

import pytest
from arrival_requests import post_forward
from declarations import OPEN
from django.contrib.auth.models import Group
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from inbox_calls import accepted_by
from inbox_helpers import arrive, url
from race_threads import a_connection_waits_for_a_lock, start_threads
from requesters import make_known
from rules import (
    activate,
    propose_and_activate,
    rule_in_force,
    two_authors,
    waiting_rule,
)
from tools import (
    allow_decisions,
    client_of,
    person,
    reviewed_tool,
    search_tool,
    superuser,
)

from reststroke.calls.decisions import DecisionRefused
from reststroke.calls.forwards import forward_call
from reststroke.models import Call, DecisionRight, Rule
from reststroke.pages.decision_view import build_decision_view
from reststroke.pages.inbox import decidable_calls
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    SUPERUSER_ONLY_DECISION,
    deciders_of,
    decision_refusal,
)
from reststroke.rules.in_force import requirements_now
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ASK = Rule.Effect.ASK
ON_HIGH = {"argument": "query", "value": "high"}


@pytest.fixture
def tool():
    tool = search_tool()
    make_known(tool)
    return tool


def member(name, tool, level):
    """Create a person whose group may decide the calls to ``tool`` up to ``level``."""
    user = person(name)
    allow_decisions(user, tool, level)
    return user


def arrive_with(query, **changes):
    return arrive(arguments={"query": query}, **changes)


def refused_code(call, user):
    """Return the code that refuses an acceptance of ``call`` by ``user``."""
    with pytest.raises(DecisionRefused) as refused:
        accepted_by(call, user)
    return refused.value.reason_code


def test_only_a_right_that_covers_the_level_of_a_call_decides_it(tool):
    rule_in_force(tool, ASK, level=2)
    below, equal = member("below", tool, 1), member("equal", tool, 2)
    call = arrive()

    assert deciders_of(str(call.pk)) == [equal]
    assert refused_code(call, below) == NO_RIGHT_TO_DECIDE
    accepted_by(call, equal)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED


def test_the_inbox_shows_a_call_only_to_a_person_whose_right_covers_its_level(tool):
    rule_in_force(tool, ASK, **ON_HIGH, level=2)
    high, low = arrive_with("high"), arrive_with("low")

    def seen(user):
        client = client_of(user)
        rows = client.get(reverse("reststroke_inbox:list")).context["rows"]
        statuses = [
            client.get(url("decision", call)).status_code for call in (high, low)
        ]
        return [row.call for row in rows], statuses

    assert seen(member("below", tool, 1)) == ([low], [404, 200])
    assert seen(member("equal", tool, 2)) == ([high, low], [200, 200])


def test_a_superuser_decides_a_level_above_the_right_of_their_group(tool):
    rule_in_force(tool, ASK, level=2)
    root = superuser("root")
    allow_decisions(root, tool, 1)
    call = arrive()

    assert deciders_of(str(call.pk)) == []
    accepted_by(call, root)

    facts = call.audit_entries.filter(person=root)
    assert [entry.reason_code for entry in facts] == [SUPERUSER_ONLY_DECISION]


def test_a_level_rule_covers_the_matching_calls_that_wait_once_it_is_activated(tool):
    author, second = two_authors()
    below = member("below", tool, 1)
    high, low = arrive_with("high"), arrive_with("low")
    rule = waiting_rule(tool, author, ASK, **ON_HIGH, level=2)
    assert decidable_calls(below) == [high, low]

    activate(rule, second)

    assert decidable_calls(below) == [low]
    assert refused_code(high, below) == NO_RIGHT_TO_DECIDE
    accepted_by(low, below)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    ("before", "step"),
    [
        pytest.param(lambda call, user: None, accepted_by, id="decision"),
        pytest.param(
            accepted_by, lambda call, user: forward_call(call.pk), id="forward"
        ),
    ],
)
def test_a_step_that_waited_for_the_call_reads_a_rule_activated_meanwhile(
    tool, before, step
):
    author, second = two_authors()
    below = member("below", tool, 1)
    rule = waiting_rule(tool, author, ASK, level=2)
    call = arrive()
    before(call, below)

    with transaction.atomic():
        Call.objects.select_for_update().get(pk=call.pk)
        worker = start_threads(lambda: step(call, below), expected=(DecisionRefused,))
        assert a_connection_waits_for_a_lock()
        activate(rule, second)
    worker.join()

    last = call.audit_entries.order_by("pk").last()
    assert (last.reason_code, last.person) == (NO_RIGHT_TO_DECIDE, below)


def test_a_call_keeps_the_level_of_its_arrival_when_its_rule_gets_weaker_or_goes(tool):
    rule = rule_in_force(tool, ASK, level=2)
    below = member("below", tool, 1)
    call = arrive()

    propose_and_activate(rule, two_authors(), ASK, level=1)
    assert decision_refusal(below, call) == NO_RIGHT_TO_DECIDE

    rule.delete()
    assert decision_refusal(below, call) == NO_RIGHT_TO_DECIDE


def activate_a_stricter_rule(tool, user):
    rule_in_force(tool, ASK, level=2)


def lower_the_right(tool, user):
    DecisionRight.objects.filter(group__in=user.groups.all()).update(level=0)


@pytest.mark.parametrize("change", [activate_a_stricter_rule, lower_the_right])
def test_the_forward_refuses_when_one_who_accepted_no_longer_covers_the_level(
    tool, change
):
    rule_in_force(tool, ASK, level=1)
    equal, below = member("equal", tool, 2), member("below", tool, 1)
    call = arrive()
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    accepted_by(call, equal)
    accepted_by(call, below)

    change(tool, below)

    assert post_forward(call.pk).json() == {
        "call": str(call.pk),
        "answer": "no",
        "reason": "no_right_to_decide",
    }
    assert call.audit_entries.order_by("pk").last().person == below


def test_an_acceptance_before_a_higher_level_counts_and_the_forward_refuses_the_call(
    tool,
):
    rule_in_force(tool, ASK, approvals_needed=2)
    below, equal = member("below", tool, 1), member("equal", tool, 2)
    call = arrive()
    accepted_by(call, below)
    rule_in_force(tool, ASK, level=2)

    accepted_by(call, equal)

    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    assert post_forward(call.pk).json()["reason"] == "no_right_to_decide"
    assert call.audit_entries.order_by("pk").last().person == below


def test_a_stored_call_with_no_tool_keeps_its_level(tool):
    rule = rule_in_force(tool, ASK, level=2)
    call = arrive()
    tool.delete()
    call.refresh_from_db()

    assert requirements_now(call) == (2, (str(rule.pk), 1), 1, None)


def test_a_call_with_emptied_arguments_counts_as_a_call_that_lacks_them(tool):
    call = arrive_with("low")
    rule = rule_in_force(tool, ASK, **ON_HIGH, level=2)
    call.arguments = None

    assert requirements_now(call) == (2, (str(rule.pk), 1), 1, None)


def test_the_list_makes_the_same_queries_for_calls_of_several_tools_and_levels(tool):
    below = member("below", tool, 1)
    for name, level in (("other", 0), ("third", 1)):
        extra = reviewed_tool(
            server="docs", name=name, sends_data_out=False, arguments=OPEN
        )
        DecisionRight.objects.create(tool=extra, group=below.groups.get(), level=1)
        rule_in_force(extra, ASK, level=level)

    def queries_of_the_list():
        with CaptureQueriesContext(connection) as queries:
            listed = decidable_calls(below)
        return len(listed), len(queries)

    arrive()
    _, one_tool = queries_of_the_list()
    arrive(tool="other")
    arrive(tool="third")

    assert queries_of_the_list() == (3, one_tool)


@pytest.fixture
def groups_and_level():
    reader = superuser("reader")

    def read(call):
        view = build_decision_view(Call.objects.get(pk=call.pk), reader)
        return view.deciding_groups, view.level_text

    return read


def test_the_decision_view_names_only_the_groups_whose_right_covers_the_level(
    tool, settings, groups_and_level
):
    settings.LANGUAGE_CODE = "en"
    for name, level in (("a", 1), ("b", 2)):
        group = Group.objects.create(name=name)
        DecisionRight.objects.create(tool=tool, group=group, level=level)
    plain = arrive()
    rule = rule_in_force(tool, ASK, **ON_HIGH, level=2)
    high = arrive_with("high")

    assert groups_and_level(plain) == (["a", "b"], "0")
    assert groups_and_level(high) == (["b"], f"2 (rule {rule.pk}, version 1)")
    DecisionRight.objects.filter(group__name="b").update(level=1)
    assert groups_and_level(high) == ([], f"2 (rule {rule.pk}, version 1)")


def test_the_decision_view_shows_the_rule_that_raised_the_level_after_the_arrival(
    tool, settings, groups_and_level
):
    settings.LANGUAGE_CODE = "en"
    first = rule_in_force(tool, ASK, level=2)
    call = arrive()
    assert groups_and_level(call)[1] == f"2 (rule {first.pk}, version 1)"

    stricter = rule_in_force(tool, ASK, level=3)

    assert groups_and_level(call)[1] == f"3 (rule {stricter.pk}, version 1)"


def delete_the_rule(tool, call, rule):
    Rule.objects.filter(pk=rule.pk).delete()
    return "2", rule


def add_a_rule_of_the_same_level(tool, call, rule):
    rule_in_force(tool, ASK, level=2)
    return "2", rule


def empty_the_arguments(tool, call, rule):
    Call.objects.filter(pk=call.pk).update(arguments=None)
    return "2", rule


@pytest.mark.parametrize(
    ("arrival", "change"),
    [
        pytest.param("high", delete_the_rule, id="rule-deleted-keeps-stored-source"),
        pytest.param(
            "high", add_a_rule_of_the_same_level, id="same-level-keeps-stored-source"
        ),
        pytest.param("low", empty_the_arguments, id="emptied-arguments"),
    ],
)
def test_the_decision_view_source_of_the_level_after_a_change_of_the_rules(
    tool, settings, groups_and_level, arrival, change
):
    settings.LANGUAGE_CODE = "en"
    stored = rule_in_force(tool, ASK, **ON_HIGH, level=2)
    call = arrive_with(arrival)

    level, source = change(tool, call, stored)

    assert groups_and_level(call)[1] == f"{level} (rule {source.pk}, version 1)"


@pytest.mark.parametrize("page", ["decision", "admin"])
def test_the_inbox_and_the_admin_show_the_level_and_the_groups(tool, settings, page):
    settings.LANGUAGE_CODE = "en"
    rule = rule_in_force(tool, ASK, level=2)
    group = Group.objects.create(name="seniors")
    DecisionRight.objects.create(tool=tool, group=group, level=2)
    Group.objects.create(name="juniors")
    DecisionRight.objects.create(tool=tool, group=Group.objects.get(name="juniors"))
    call = arrive()
    address = {
        "decision": url("decision", call),
        "admin": reverse("admin:reststroke_call_refuse", args=[call.pk]),
    }[page]

    html = client_of(superuser("reader")).get(address).content.decode()

    label, cell = ("dt", "dd") if page == "decision" else ("th", "td")
    assert (
        f"<{label}>sensitivity level</{label}><{cell}>2 (rule {rule.pk}, version 1)</{cell}>"
        in html
    )
    assert "seniors" in html
    assert "juniors" not in html
