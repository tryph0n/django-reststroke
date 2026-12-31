"""Who may open a call, and what the other persons read of its refusal."""

from itertools import product
from uuid import uuid4

import pytest
from declarations import OPEN
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation
from inbox_helpers import arrive, url
from requesters import make_known, make_requester
from rules import activate, rule_in_force, two_authors, waiting_rule
from tools import (
    allow_decisions,
    client_of,
    person,
    reviewed_tool,
    search_tool,
    staff,
)

from reststroke.calls.decisions import AGAINST_POLICY, OTHER, decide
from reststroke.models import (
    AgentToolRight,
    Call,
    Decision,
    DecisionRight,
    OwnCallRight,
    Rule,
    Tool,
)
from reststroke.pages.reasons import page_reason
from reststroke.rights import (
    CallAccess,
    call_access,
    calls_open_to,
    decidable_calls_of,
    decision_refusals,
)
from reststroke.rules.in_force import rules_in_force

pytestmark = pytest.mark.django_db

ASK = Rule.Effect.ASK
ON_HIGH = {"argument": "query", "value": "high"}
NOT_SHOWN = "Only the persons who can open this call read the details."


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool)


def member(tool, level, name="member"):
    """Create a person whose group may decide the calls to ``tool`` up to ``level``."""
    user = person(name)
    allow_decisions(user, tool, level)
    return user


def access_to(user, *calls):
    """Return the access of ``user`` to each call, read again as a page reads it."""
    stored = Call.objects.filter(pk__in=[call.pk for call in calls])
    found = call_access(user, stored.select_related("tool"))
    return [found[call.pk] for call in calls]


def covering_member(tool, known):
    return member(tool, 1)


def member_below_the_level(tool, known):
    return member(tool, 0)


def superuser_who_is_not_staff(tool, known):
    return person("root", is_superuser=True)


def the_requester(tool, known):
    return known


def the_requester_who_may_decide(tool, known):
    allow_decisions(known, tool, 1)
    return known


def the_requester_whose_own_calls_are_reserved(tool, known):
    allow_decisions(known, tool, 1)
    group = allow_decisions(person("elsewhere"), tool, 1)
    OwnCallRight.objects.create(tool=tool, group=group)
    return known


def staff_who_may_view_calls(tool, known):
    return staff("viewer", ("view_call",))


@pytest.mark.parametrize(
    ("make_reader", "access"),
    [
        (covering_member, CallAccess.DECIDES),
        (member_below_the_level, None),
        (superuser_who_is_not_staff, CallAccess.DECIDES),
        (the_requester, CallAccess.REQUESTER),
        (the_requester_who_may_decide, CallAccess.DECIDES),
        (the_requester_whose_own_calls_are_reserved, CallAccess.REQUESTER),
        (staff_who_may_view_calls, CallAccess.STAFF),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_a_person_opens_a_call_by_the_first_right_that_holds(
    tool, known, make_reader, access
):
    rule_in_force(tool, ASK, level=1)
    reader = make_reader(tool, known)

    assert access_to(reader, arrive()) == [access]


def test_a_rule_activated_after_the_arrival_closes_the_calls_that_it_raises(
    tool, known
):
    author, second = two_authors()
    reader = member(tool, 1)
    high, low = (arrive(arguments={"query": query}) for query in ("high", "low"))
    rule = waiting_rule(tool, author, ASK, **ON_HIGH, level=2)
    assert access_to(reader, high, low) == [CallAccess.DECIDES] * 2

    activate(rule, second)

    assert access_to(reader, high, low) == [None, CallAccess.DECIDES]


def test_a_call_of_a_removed_tool_opens_only_for_its_requester_and_for_staff(
    tool, known
):
    call = arrive()
    readers = [
        member(tool, 5),
        person("root", is_superuser=True),
        known,
        staff("viewer", ("view_call",)),
    ]
    Tool.objects.filter(pk=tool.pk).delete()

    assert [access_to(reader, call) for reader in readers] == [
        [None],
        [None],
        [CallAccess.REQUESTER],
        [CallAccess.STAFF],
    ]


def test_an_inactive_person_opens_no_call_by_any_right(tool, known):
    call = arrive()
    known.is_active = False
    known.is_staff = known.is_superuser = True
    known.save()

    assert access_to(known, call) == [None]


def test_the_number_of_queries_is_the_same_for_calls_of_several_tools_and_levels(
    tool, known
):
    other = reviewed_tool(
        server="docs", name="other", sends_data_out=False, arguments=tool.arguments
    )
    AgentToolRight.objects.create(agent=arrive().agent, tool=other)
    reader = member(tool, 1)
    reader.groups.add(allow_decisions(person("elsewhere"), other, 2))
    known.groups.add(reader.groups.first())
    for ruled in (tool, other):
        rule_in_force(ruled, ASK, **ON_HIGH, level=2)
    low = arrive(arguments={"query": "low"})
    calls = [
        low,
        arrive(arguments={"query": "high"}),
        arrive(tool="other", arguments={"query": "low"}),
        arrive(tool="other", arguments={"query": "high"}),
    ]

    def count(user, *asked):
        user = type(user).objects.get(pk=user.pk)
        with CaptureQueriesContext(connection) as queries:
            found = access_to(user, *asked)
        return found, len(queries)

    decides = CallAccess.DECIDES
    for_several, queries = count(reader, *calls)
    assert for_several == [decides, None, decides, decides]
    assert count(reader, low) == ([decides], queries)
    assert count(known, *calls)[1] == count(known, low)[1]


def inactive_member(tool, known):
    user = member(tool, 5)
    user.is_active = False
    user.save()
    return user


def member_above_every_level(tool, known):
    return member(tool, 2)


def staff_who_views_the_calls(tool, known):
    return staff("viewer", ("view_call",))


@pytest.mark.parametrize(
    ("reader", "expected"),
    [
        (member_below_the_level, {"other text", "number as a text", "own"}),
        (member_above_every_level, None),
        (staff_who_views_the_calls, None),
        (the_requester, {"own"}),
        (inactive_member, set()),
    ],
)
def test_the_query_of_the_calls_that_open_reads_the_level_of_the_rules_today(
    tool, known, reader, expected
):
    """The rule compares a text, so a number and a missing argument give its level."""
    others = make_requester(tool, "someone")
    given = {
        "own": {"query": "low"},
        "text of the rule": {"query": "high"},
        "other text": {"query": "low"},
        "number": {"query": 1},
        "number as a text": {"query": "1"},
        "null": {"query": None},
        "missing": {},
    }
    calls = {
        arrive(
            arguments=arguments,
            requester="requester" if name == "own" else others.get_username(),
        ).pk: name
        for name, arguments in given.items()
    }
    rule_in_force(tool, ASK, **ON_HIGH, level=2)

    found = calls_open_to(reader(tool, known), tool, most_groups=20)

    assert {calls[call.pk] for call in found} == (
        set(given) if expected is None else expected
    )


def test_the_query_of_the_calls_that_open_gives_up_above_its_number_of_groups(
    tool, known
):
    rule_in_force(tool, ASK, **ON_HIGH, level=2)
    reader = member(tool, 0)
    low, _ = (arrive(arguments={"query": query}) for query in ("low", "high"))

    assert calls_open_to(reader, tool, most_groups=1) is None
    assert calls_open_to(reader, tool, most_groups=2).get() == low


@pytest.mark.parametrize(
    "reader", [member_above_every_level, staff_who_views_the_calls]
)
def test_an_argument_makes_no_groups_for_a_person_from_whom_no_rule_hides_a_call(
    tool, known, reader
):
    calls = {arrive(arguments={"query": query}) for query in ("low", "high")}
    rule_in_force(tool, ASK, **ON_HIGH, level=2)

    found = calls_open_to(reader(tool, known), tool, most_groups=1)

    assert found is not None
    assert set(found) == calls


def test_the_query_of_the_calls_that_open_takes_no_more_queries_for_more_groups(
    tool, known
):
    rule_in_force(tool, ASK, **ON_HIGH, level=2)
    reader = member(tool, 0)

    def queries():
        user = type(reader).objects.get(pk=reader.pk)
        with CaptureQueriesContext(connection) as captured:
            list(calls_open_to(user, tool, most_groups=20))
        return len(captured)

    arrive(arguments={"query": "low"})
    for_one = queries()
    for value in ("high", "a", "b"):
        arrive(arguments={"query": value})

    assert queries() == for_one


def refused_by(user, reason_code, details):
    call = arrive(arguments={"query": "high"})
    decide(
        call,
        user,
        Decision.Outcome.REFUSED,
        details,
        fingerprint=call.fingerprint,
        reason_code=reason_code,
    )
    return call


def test_the_two_places_show_the_reason_and_not_the_details_of_a_call_above_the_level(
    tool, known, settings
):
    settings.LANGUAGE_CODE = "en"
    rule_in_force(tool, ASK, **ON_HIGH, level=2)
    covering = member(tool, 2, "covering")
    refused_by(covering, OTHER, "details-5d21")
    refused_by(covering, AGAINST_POLICY, "")
    old = refused_by(covering, OTHER, "text-5d21")
    Decision.objects.filter(call=old).update(reason_code="")
    waiting = arrive(arguments={"query": "low"})

    def shown_to(user):
        client = client_of(user)
        history = client.get(reverse("reststroke_inbox:follow_up_tool", args=[tool.pk]))
        decision = client.get(url("decision", waiting))
        return (
            [
                "\n".join(filter(None, (row.reason, row.details)))
                for row in history.context["rows"]
                if row.reason
            ],
            [text for _, text in decision.context["decision_view"].earlier_refusals],
            history.content.decode() + decision.content.decode(),
        )

    policy = "Asked for, but not allowed here"
    hidden = [NOT_SHOWN, f"{policy}\n{NOT_SHOWN}", f"Other\n{NOT_SHOWN}"]
    in_history, in_decision, pages = shown_to(member(tool, 1))
    assert (in_history, in_decision) == (hidden, hidden)
    assert "5d21" not in pages

    read = ["text-5d21", policy, "Other\ndetails-5d21"]
    assert shown_to(covering)[:2] == (read, read)


def test_the_reason_of_a_rule_has_no_sentence_on_details():
    by_rule = Decision(rule="4", reason="refused_by_rule")

    with translation.override("en"):
        shown = page_reason(by_rule, by_rule.reason, emptied=False, may_open=False)

    assert shown == "Refused by a rule"


def member_who_decides_two_tools(tool, reserved):
    user = member(tool, 1)
    DecisionRight.objects.create(tool=reserved, group=user.groups.get(), level=1)
    return user


def inactive_member_of_two_tools(tool, reserved):
    user = member_who_decides_two_tools(tool, reserved)
    user.is_active = False
    user.save()
    return user


def superuser_with_no_right(tool, reserved):
    return person("root", is_superuser=True)


@pytest.mark.parametrize(
    ("make_reader", "some"),
    [
        (member_who_decides_two_tools, True),
        (inactive_member_of_two_tools, False),
        (superuser_with_no_right, True),
    ],
)
def test_the_query_of_the_calls_to_decide_gives_the_calls_that_each_check_allows(
    tool, known, make_reader, some
):
    """Compare ``decidable_calls_of()`` with ``decision_refusals()`` on each kind of call."""
    template = arrive()
    reserved, no_right = (
        reviewed_tool(server="docs", name=name, arguments=OPEN)
        for name in ("reserved", "no-right")
    )
    reader = make_reader(tool, reserved)
    OwnCallRight.objects.create(tool=reserved, group=Group.objects.create(name="own"))
    for level, value in ((1, "low"), (2, "high")):
        rule_in_force(tool, ASK, "query", value, level=level)
    classes = (Call.RightsClass.ABOVE, template.rights_class)
    kinds = product(
        (tool, reserved, no_right),
        (known, reader),
        classes,
        (0, 1, 2),
        ({"query": "high"}, {"query": "low"}, {}),
    )
    for of_tool, requester, rights_class, level, arguments in kinds:
        template.pk, template.stable_id = None, uuid4()
        template._state.adding = True
        template.tool, template.requester = of_tool, requester
        template.rights_class, template.level = rights_class, level
        template.arguments = arguments
        template.save()
    calls = Call.objects.select_related("tool")

    rules = rules_in_force([tool.pk, reserved.pk, no_right.pk])

    scope = decidable_calls_of(reader, [tool.pk, reserved.pk, no_right.pk], rules)
    found = {
        call.pk
        for call in scope.stored
        if scope.covers(call.tool_id, call.arguments or {})
    }

    refusals = decision_refusals(reader, calls, rules)
    assert found == {pk for pk, code in refusals.items() if code is None}
    assert bool(found) == some
    assert len(found) < len(refusals)
