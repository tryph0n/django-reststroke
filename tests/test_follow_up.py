"""The page "Follow-up": its menu and rights, and what a row shows of a call."""

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse
from inbox_helpers import arrive
from proposal_calls import decided_call
from requesters import make_known
from rules import activate, two_authors, waiting_rule
from tools import allow_decisions, client_of, person, search_tool, superuser

from reststroke.calls.decisions import decide
from reststroke.models import AuditEntry, Call, Decision, Rule, RuleRight, TeamManager
from reststroke.pages.follow_up import call_sight
from reststroke.rights import CallAccess
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ACCEPTED = Decision.Outcome.ACCEPTED
REFUSED = Decision.Outcome.REFUSED
DECIDED, MINE, COUNTS, TOOLS = (
    "Decided by me",
    "In my name",
    "Decisions by person",
    "By tool",
)
NOT_SHOWN = "Only the persons who can open this call read the details."


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


def view_url(slug):
    return reverse("reststroke_inbox:follow_up_view", args=[slug])


def menu_of(user):
    response = client_of(user).get(reverse("reststroke_inbox:follow_up"))
    assert response.status_code == 200
    return [entry.label for entry in response.context["menu"]]


def the_decider(tool, known):
    return person("decider", tool)


def the_rule_writer(tool, known):
    writer = person("writer")
    group = Group.objects.create(name="writers")
    RuleRight.objects.create(tool=tool, group=group)
    writer.groups.add(group)
    return writer


def the_manager(tool, known):
    team = Group.objects.create(name="sales")
    boss = person("boss")
    TeamManager.objects.create(person=boss, group=team)
    person("ann", groups=[team])
    return boss


def the_superuser(tool, known):
    return superuser("root")


def the_requester(tool, known):
    return known


@pytest.mark.parametrize(
    ("make_reader", "counts_setting", "labels"),
    [
        (the_decider, True, [DECIDED, MINE, TOOLS]),
        (the_rule_writer, True, [MINE, TOOLS]),
        (the_manager, True, [MINE, COUNTS]),
        (the_manager, False, [MINE]),
        (the_superuser, True, [DECIDED, MINE, COUNTS, TOOLS]),
        (the_superuser, False, [DECIDED, MINE, TOOLS]),
        (the_requester, True, [MINE]),
    ],
    ids=lambda case: getattr(case, "__name__", None),
)
def test_each_person_sees_the_views_of_their_rights_and_no_other(
    tool, known, settings, make_reader, counts_setting, labels
):
    settings.RESTSTROKE_DECISION_COUNTS = counts_setting
    reader = make_reader(tool, known)

    assert menu_of(reader) == labels


def test_the_page_opens_on_decided_by_me_or_on_in_my_name(tool, known):
    decider = the_decider(tool, known)

    on_decided = client_of(decider).get(reverse("reststroke_inbox:follow_up"))
    on_mine = client_of(known).get(reverse("reststroke_inbox:follow_up"))

    assert on_decided.context["title"] == DECIDED
    assert on_mine.context["title"] == MINE


@pytest.mark.parametrize("slug", ["decided", "counts", "tools", "unknown"])
def test_a_view_that_the_person_may_not_see_gives_not_found(tool, known, slug):
    assert client_of(known).get(view_url(slug)).status_code == 404


@pytest.mark.parametrize(
    ("access", "url", "shows_value", "may_open"),
    [
        (CallAccess.DECIDES, True, True, True),
        (CallAccess.REQUESTER, False, True, True),
        (CallAccess.STAFF, False, True, True),
        (None, False, False, False),
    ],
)
def test_the_sight_of_a_call_follows_the_right_of_the_reader(
    tool, known, access, url, shows_value, may_open
):
    tool.main_argument = "query"
    tool.save()
    call = Call.objects.select_related("tool").get(
        pk=arrive(arguments={"query": "cats"}).pk
    )

    sight = call_sight(call, access)

    assert bool(sight.url) is url
    assert (sight.value is not None) is shows_value
    assert sight.may_open is may_open
    assert sight.action


def test_a_call_that_a_level_rule_closed_to_the_decider_shows_no_link_value_or_details(
    tool, known
):
    decider = person("decider")
    allow_decisions(decider, tool, 1)
    call = arrive(arguments={"query": "high"})
    Decision.objects.create(
        call=call,
        outcome=REFUSED,
        decided_by=decider,
        reason_code="other",
        reason="a secret detail",
    )
    client = client_of(decider)
    [before] = client.get(view_url("decided")).context["rows"]
    author, second = two_authors()
    activate(
        waiting_rule(
            tool,
            author,
            Rule.Effect.ASK,
            argument="query",
            value="high",
            level=2,
        ),
        second,
    )

    response = client.get(view_url("decided"))

    [after] = response.context["rows"]
    assert before.sight.url == reverse("reststroke_inbox:decision", args=[call.pk])
    assert before.details == "a secret detail"
    assert after.sight.url == ""
    assert after.sight.value is None
    assert after.details == NOT_SHOWN
    assert "a secret detail" not in response.content.decode()


def tool_url(tool):
    return reverse("reststroke_inbox:follow_up_tool", args=[tool.pk])


def test_a_call_that_a_level_rule_closed_to_the_decider_shows_no_link_value_or_details_by_tool(
    tool, known
):
    decider = person("decider")
    allow_decisions(decider, tool, 1)
    call = arrive(arguments={"query": "high"})
    decide(
        call,
        decider,
        REFUSED,
        "a secret detail",
        fingerprint=call.compute_fingerprint(),
        reason_code="other",
    )
    client = client_of(decider)
    [before] = client.get(tool_url(tool)).context["rows"]
    author, second = two_authors()
    activate(
        waiting_rule(
            tool,
            author,
            Rule.Effect.ASK,
            argument="query",
            value="high",
            level=2,
        ),
        second,
    )

    response = client.get(tool_url(tool))

    [after] = response.context["rows"]
    assert before.sight.url == reverse("reststroke_inbox:decision", args=[call.pk])
    assert "a secret detail" in before.reason
    assert (after.sight.url, after.sight.value, after.agent) == ("", None, "")
    assert after.reason.endswith(NOT_SHOWN)
    assert "a secret detail" not in response.content.decode()
    assert known.get_username() in response.content.decode()


@pytest.mark.parametrize(
    ("setup", "labels"),
    [
        ("nothing", []),
        ("observed", ["Rules on trial"]),
        ("proposed", ["Proposed rules"]),
    ],
)
def test_the_page_of_a_tool_links_its_rules_only_when_there_are_some(
    tool, known, setup, labels
):
    reader = person("reader")
    allow_decisions(reader, tool)
    group = Group.objects.create(name="reader-writers")
    RuleRight.objects.create(tool=tool, group=group)
    reader.groups.add(group)
    if setup == "observed":
        AuditEntry.objects.create(
            call=arrive(),
            reason_code="observed_ask",
            rule="7",
            rule_version=1,
            old_status="pending",
            new_status="pending",
        )
    if setup == "proposed":
        decided_call(tool, {"q": "a"}, "refuse", by=reader, minutes=0)
        decided_call(tool, {"q": "a"}, "refuse", by=reader, minutes=5)

    response = client_of(reader).get(tool_url(tool))

    assert [link.label for link in response.context["links"]] == labels


def test_the_calls_of_one_request_are_in_one_group_with_the_message_once(tool, known):
    together = [arrive() for _ in range(3)]
    alone, other_message = arrive(), arrive()
    Call.objects.filter(pk__in=[call.pk for call in together]).update(
        requester_message="please"
    )
    Call.objects.filter(pk=other_message.pk).update(requester_message="another")
    Call.objects.filter(pk=alone.pk).update(requester_message="")

    response = client_of(known).get(view_url("mine"))

    groups = response.context["groups"]
    assert sorted(
        (group.message, sorted(row.call.pk for row in group.shown)) for group in groups
    ) == sorted(
        [
            ("please", sorted(call.pk for call in together)),
            ("another", [other_message.pk]),
            ("", [alone.pk]),
        ]
    )
    assert response.content.decode().count("please") == 1


@pytest.mark.parametrize(
    ("old", "query", "slug"),
    [
        ("decided", "", "decided"),
        ("decided", "?page=2", "decided"),
        ("mine", "", "mine"),
        ("mine", "?page=3", "mine"),
        ("team_counts", "?first=2026-03-01&last=2026-03-10&page=2", "counts"),
    ],
)
def test_an_old_address_leads_to_its_view_and_keeps_the_page_number(old, query, slug):
    response = client_of(person("anyone")).get(
        reverse(f"reststroke_inbox:{old}") + query
    )

    assert response.status_code == 301
    assert response.url == view_url(slug) + query


@pytest.mark.parametrize("query", ["", "?page=2"])
def test_the_old_addresses_of_the_tools_lead_to_the_view_and_the_page_of_the_tool(
    tool, query
):
    reader = client_of(person("anyone"))

    all_tools = reader.get(reverse("reststroke_inbox:history") + query)
    one_tool = reader.get(
        reverse("reststroke_inbox:tool_history", args=[tool.pk]) + query
    )

    assert (all_tools.status_code, all_tools.url) == (301, view_url("tools") + query)
    assert (one_tool.status_code, one_tool.url) == (301, tool_url(tool) + query)


def test_a_call_that_a_rule_accepted_opens_from_its_line_for_a_requester_who_decides(
    tool, known
):
    allow_decisions(known, tool, 1)
    call = arrive()
    Decision.objects.create(call=call, outcome=ACCEPTED, rule="48213")
    Call.objects.filter(pk=call.pk).update(status=CallStatus.ACCEPTED)

    response = client_of(known).get(view_url("mine"))

    [group] = response.context["groups"]
    assert [row.call.pk for row in group.by_rule] == [call.pk]
    assert group.shown == []
    assert (
        f'<li>No. {call.pk}: <a href="{reverse("reststroke_inbox:decision", args=[call.pk])}">'
        in response.content.decode()
    )
