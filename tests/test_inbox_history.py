import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from inbox_calls import accepted_by, refused_at_arrival
from inbox_helpers import arrive
from requesters import make_known
from rules import rule_in_force
from tools import (
    client_of,
    person,
    reviewed_tool,
    search_tool,
    sign_in_filter,
    superuser,
)

from reststroke.calls.decisions import decide
from reststroke.calls.forwards import forward_call
from reststroke.content_emptying import empty_content
from reststroke.models import (
    AuditEntry,
    Call,
    CallRight,
    Decision,
    DecisionRight,
    Rule,
    RuleRight,
    Tool,
)
from reststroke.rules.evaluation import REFUSED_BY_RULE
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
            rf'<a class="reststroke-tab" href="{reverse("reststroke_inbox:follow_up")}"'
            r' aria-current="page">Follow-up</a>',
            page.content.decode(),
        )
    assert on_history.context["tool_name"] == "docs/search"


def test_a_superuser_with_no_decision_right_sees_the_tool_and_its_history(tool):
    boss = superuser("boss")

    on_list = client_of(boss).get(reverse(LIST))

    assert on_list.status_code == 200
    assert [row.name for row in on_list.context["rows"]] == ["docs/search"]
    assert history_of(boss, tool).status_code == 200


def test_the_tab_follow_up_comes_after_to_decide_and_before_my_rules(decider, settings):
    settings.LANGUAGE_CODE = "en"

    page = client_of(decider).get(reverse(LIST)).content.decode()

    tabs = re.findall(r'class="reststroke-tab"[^>]*>([^<]*)<', page)
    assert tabs[:3] == ["To decide (0)", "Follow-up", "My rules"]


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
    no_tab = client_of(nobody).get(
        reverse("reststroke_inbox:follow_up_view", args=["mine"])
    )

    assert "docs/other" not in listed
    assert no_list.status_code == no_right.status_code == missing.status_code == 404
    assert no_right.content == missing.content
    assert ">By tool" not in no_tab.content.decode()


def test_the_history_lists_only_the_calls_to_the_tool_newest_first(
    tool, known, decider
):
    other = reviewed_tool(server="docs", name="other")
    older, newer = arrive(), arrive()
    Call.objects.filter(pk=arrive().pk).update(tool=other)

    rows = history_of(decider, tool).context["rows"]

    assert [row.call.pk for row in rows] == [newer.pk, older.pk]


def forwarded_by_a_rule(known, tool, decider):
    group = Group.objects.create(name="callers")
    CallRight.objects.create(tool=tool, group=group)
    known.groups.add(group)
    rule_in_force(tool, Rule.Effect.ACCEPT)
    call = arrive(answer="yes")
    assert forward_call(call.pk)[0].status == CallStatus.FORWARDED
    return call


def forwarded_by_a_rule_with_no_version(known, tool, decider):
    call = forwarded_by_a_rule(known, tool, decider)
    Decision.objects.filter(call=call).update(rule_version=None)
    return call


def refused_by_a_person(known, tool, decider):
    call = arrive()
    decide(
        call,
        decider,
        REFUSE,
        "Too late",
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )
    return call


def accepted_by_a_person(known, tool, decider):
    call = arrive()
    accepted_by(call, decider)
    return call


def pending(known, tool, decider):
    return arrive()


@pytest.mark.parametrize(
    ("build", "expected"),
    [
        (forwarded_by_a_rule, ("rule {rule}, version 1", "")),
        (forwarded_by_a_rule_with_no_version, ("rule {rule}", "")),
        (accepted_by_a_person, ("decider", "")),
        (refused_by_a_person, ("decider", "Other\nToo late")),
        (refused_at_arrival, ("", "Not allowed, see the audit")),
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
    cells = re.findall(r"<td>([^<]*(?:<br>[^<]*)?)</td>", response.content.decode())

    assert (row.decided_by, row.reason) == (
        by.format(rule=rule.pk if rule else ""),
        reason,
    )
    assert cells[2:4] == [
        row.decided_by or "—",
        row.reason.replace("\n", "<br>") or "—",
    ]


def test_details_that_equal_the_code_of_a_rule_show_as_written_and_a_rule_shows_its_label(
    tool, known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    by_person = arrive()
    decide(
        by_person,
        decider,
        REFUSE,
        REFUSED_BY_RULE,
        fingerprint=by_person.compute_fingerprint(),
        reason_code="other",
    )
    rule_in_force(tool, Rule.Effect.REFUSE)
    by_rule = arrive(answer="no")

    rows = {
        row.call.pk: row.reason for row in history_of(decider, tool).context["rows"]
    }
    assert rows == {
        by_person.pk: f"Other\n{REFUSED_BY_RULE}",
        by_rule.pk: "Refused by a rule",
    }


def test_the_history_and_the_calls_in_my_name_show_the_emptied_details_of_a_person(
    tool, known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    refused_by_a_person(known, tool, decider)
    refused_at_arrival(known, tool, decider)

    def mine_reasons():
        response = client_of(known).get(
            reverse("reststroke_inbox:follow_up_view", args=["mine"])
        )
        return [
            row.reason
            for group in response.context["groups"]
            for row in group.shown + group.by_rule
        ]

    def history_reasons():
        return [row.reason for row in history_of(decider, tool).context["rows"]]

    before = {"history": history_reasons(), "mine": mine_reasons()}

    empty_content(0, now=timezone.now() + timedelta(days=2))
    after = {"history": history_reasons(), "mine": mine_reasons()}

    emptied = "Other\nDetails emptied, if there were any."
    not_allowed = "Not allowed, see the audit"
    for name, reasons in before.items():
        assert sorted(reasons) == sorted(["Other\nToo late", not_allowed])
        assert sorted(after[name]) == sorted([emptied, not_allowed])


def test_a_tool_name_and_a_user_name_with_a_hidden_character_show_it_as_an_escape(
    tool, known, decider
):
    arrive()
    Tool.objects.filter(pk=tool.pk).update(name="se" + chr(0x202E) + "arch")
    get_user_model().objects.filter(pk=known.pk).update(
        **sign_in_filter("re" + chr(0x200B) + "q")
    )

    on_list = client_of(decider).get(reverse(LIST)).content.decode()
    on_history = history_of(decider, tool).content.decode()

    assert "docs/se\\u202earch" in on_list
    assert "docs/se\\u202earch" in on_history
    assert "re\\u200bq" in on_history
    assert chr(0x202E) not in on_list + on_history
    assert chr(0x200B) not in on_history


def test_the_history_has_one_hundred_rows_to_a_page(tool, known, decider):
    first = arrive()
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
        arrive()
        refused_by_a_person(known, tool, decider)
        accepted_by_a_person(known, tool, decider)

    add_calls()
    one = (count(LIST), count(HISTORY, tool.pk))
    second = reviewed_tool(server="docs", name="second")
    DecisionRight.objects.create(tool=second, group=decider.groups.get())
    for _ in range(3):
        add_calls()

    assert (count(LIST), count(HISTORY, tool.pk)) == one


OBSERVATION = "reststroke_inbox:tool_observation"


def observe(call, code, rule="7", version=1):
    return AuditEntry.objects.create(
        call=call,
        reason_code=code,
        rule=rule,
        rule_version=version,
        old_status=call.status,
        new_status=call.status,
    )


def rule_writer(tool):
    writer = person("writer")
    group = Group.objects.create(name="writers")
    RuleRight.objects.create(tool=tool, group=group)
    writer.groups.add(group)
    return writer


def test_a_person_who_may_decide_a_tool_also_sees_its_observation_page(
    tool, known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    call = arrive()
    observe(call, "observed_refuse")
    list_url = reverse(LIST)

    on_list = client_of(decider).get(list_url).content.decode()
    page = client_of(decider).get(reverse(OBSERVATION, args=[tool.pk]))

    assert f'href="{reverse(OBSERVATION, args=[tool.pk])}"' in on_list
    assert page.status_code == 200
    assert re.search(
        rf'<a class="reststroke-tab" href="{reverse("reststroke_inbox:follow_up")}"'
        r' aria-current="page">Follow-up</a>',
        page.content.decode(),
    )


def test_a_person_with_only_the_rule_right_sees_the_observation_page_and_no_call(
    tool, known, settings
):
    settings.LANGUAGE_CODE = "en"
    writer = rule_writer(tool)
    other = reviewed_tool(server="docs", name="other")
    observe(arrive(), "observed_ask")

    on_list = client_of(writer).get(reverse(LIST))
    page = client_of(writer).get(reverse(OBSERVATION, args=[tool.pk]))
    html = page.content.decode()

    assert on_list.status_code == page.status_code == 200
    assert [row.name for row in on_list.context["rows"]] == ["docs/search"]
    assert [row.url for row in on_list.context["rows"]] == [""]
    assert 'aria-current="page">Follow-up</a>' in html
    assert "/calls/" not in html
    assert known.get_username() not in html
    assert history_of(writer, tool).status_code == 404
    assert (
        client_of(writer).get(reverse(OBSERVATION, args=[other.pk])).status_code == 404
    )
    assert (
        client_of(person("nobody"))
        .get(reverse(OBSERVATION, args=[tool.pk]))
        .status_code
        == 404
    )


def test_the_observation_page_lists_the_codes_of_this_tool_only_with_the_status_now(
    tool, known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    other = reviewed_tool(server="docs", name="other")
    first, second, third = arrive(), arrive(), arrive()
    older = observe(first, "observed_accept", rule="3", version=2)
    newer = observe(second, "observed_failed", rule="9", version=None)
    waits = observe(arrive(), "observed_accept_waits", rule="4", version=1)
    observe(third, "tool_to_review")
    observe(arrive(), "observed_ask")
    Call.objects.filter(pk=Call.objects.latest("pk").pk).update(tool=other)
    Call.objects.filter(pk=first.pk).update(status=CallStatus.ACCEPTED)

    page = client_of(decider).get(reverse(OBSERVATION, args=[tool.pk]))

    assert [
        (row.entry.pk, row.rule, row.given, row.entry.call.status)
        for row in page.context["rows"]
    ] == [
        (
            waits.pk,
            "rule 4, version 1",
            'An "accept" rule on trial matched, but the call would have waited for a person',
            CallStatus.PENDING,
        ),
        (
            newer.pk,
            "rule 9",
            "A rule on trial could not compare its argument",
            CallStatus.PENDING,
        ),
        (
            older.pk,
            "rule 3, version 2",
            "A rule on trial would have accepted the call",
            CallStatus.ACCEPTED,
        ),
    ]
    assert "accepted" in page.content.decode().lower()


def test_the_observation_page_keeps_the_entries_of_a_deleted_rule_and_has_an_empty_state(
    tool, known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    empty = client_of(decider).get(reverse(OBSERVATION, args=[tool.pk]))
    rule = rule_in_force(tool, Rule.Effect.ACCEPT)
    number = rule.pk
    observe(arrive(), "observed_accept", rule=str(rule.pk))
    rule.delete()

    page = client_of(decider).get(reverse(OBSERVATION, args=[tool.pk]))

    assert "No rule on trial matched a call" in empty.content.decode()
    assert [row.rule for row in page.context["rows"]] == [f"rule {number}, version 1"]


def test_the_observation_page_has_one_hundred_rows_and_a_fixed_number_of_queries(
    tool, known, decider
):
    def count():
        client = client_of(decider)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse(OBSERVATION, args=[tool.pk]))
        return len(queries)

    call = arrive()
    observe(call, "observed_ask")
    one = count()
    AuditEntry.objects.bulk_create(
        AuditEntry(
            call=call,
            requester=call.requester,
            reason_code="observed_ask",
            rule=str(100 + index),
            rule_version=1,
            new_status=call.status,
        )
        for index in range(100)
    )

    page_one = client_of(decider).get(reverse(OBSERVATION, args=[tool.pk]))
    page_two = client_of(decider).get(reverse(OBSERVATION, args=[tool.pk]), {"page": 2})

    assert (len(page_one.context["rows"]), len(page_two.context["rows"])) == (100, 1)
    assert count() == one
