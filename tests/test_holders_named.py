"""The delete page of a kind or an agent says what holds it (#458)."""

import pytest
from agents import agent_key, make_agent
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rules import rule_in_force, waiting_rule
from tools import client_of, ready, reviewed_tool, search_tool, staff, superuser

from reststroke.calls.arrivals import receive_call
from reststroke.models import (
    Agent,
    AgentSession,
    AgentToolRight,
    Call,
    KindOfWork,
    RuleVersion,
    Tool,
    WaitingRuleText,
)

pytestmark = pytest.mark.django_db

MISSING = "permission to delete"
KIND_DELETE = ("delete_kindofwork", "view_kindofwork")


@pytest.fixture(autouse=True)
def _english(settings):
    settings.LANGUAGE_CODE = "en"


def _delete_url(model, pk):
    return reverse(f"admin:reststroke_{model}_delete", args=[pk])


def _search_tool():
    return Tool.objects.filter(name="search").first() or search_tool()


def _held_by_tools(kind, number):
    for index in range(number):
        reviewed_tool(server="docs", name=f"tool-{kind.pk}-{index}", kind=kind)


def _held_by_calls(kind, number):
    tool = _search_tool()
    if not Agent.objects.exists():
        ready(tool)
    for _ in range(number):
        call = receive_call(
            agent_key=agent_key("assistant"),
            requester="requester",
            server="docs",
            tool="search",
            session_reference="session-1",
            origin_reference=f"origin-{Call.objects.count()}",
            arguments={"q": "x"},
        )
        Call.objects.filter(pk=call.pk).update(kind=kind)


def _held_by_versions(kind, number):
    tool = _search_tool()
    for _ in range(number):
        rule_in_force(tool, kind=kind)


def _held_by_waiting_texts(kind, number):
    tool = _search_tool()
    for _ in range(number):
        waiting_rule(tool, kind=kind)


HOLDERS = {
    "tool": (Tool, "Tools", _held_by_tools, "view_tool", "reststroke_tool_changelist"),
    "call": (Call, "Calls", _held_by_calls, "view_call", "reststroke_call_changelist"),
    "version": (
        RuleVersion,
        "Rule versions",
        _held_by_versions,
        "view_ruleversion",
        "reststroke_ruleversion_changelist",
    ),
    "waiting": (
        WaitingRuleText,
        "Waiting rule texts",
        _held_by_waiting_texts,
        "view_rule",
        "reststroke_rule_changelist",
    ),
}


@pytest.mark.parametrize("holder", HOLDERS)
def test_a_superuser_reads_the_type_and_the_number_of_each_holder_of_a_kind_and_nothing_is_deleted(
    client, holder
):
    _model, label, make, _permission, _list = HOLDERS[holder]
    kind = KindOfWork.objects.create(name="Pay")
    make(kind, 2)
    client.force_login(superuser("boss"))

    page = client.get(_delete_url("kindofwork", kind.pk))
    posted = client.post(_delete_url("kindofwork", kind.pk), {"post": "yes"})

    assert page.status_code == 200
    assert f"{label}: 2" in page.content.decode()
    assert MISSING not in page.content.decode()
    assert posted.status_code == 200
    assert f"{label}: 2" in posted.content.decode()
    assert KindOfWork.objects.filter(pk=kind.pk).exists()


def test_a_superuser_reads_the_calls_and_the_sessions_that_hold_an_agent_and_nothing_is_deleted(
    client,
):
    _held_by_calls(None, 1)
    agent = Agent.objects.get()
    AgentSession.objects.create(agent=agent, reference="session-2")
    client.force_login(superuser("boss"))

    page = client.get(_delete_url("agent", agent.pk))
    posted = client.post(_delete_url("agent", agent.pk), {"post": "yes"})

    assert page.status_code == 200
    assert "Calls: 1" in page.content.decode()
    assert "Sessions: 2" in page.content.decode()
    assert MISSING not in page.content.decode()
    assert posted.status_code == 200
    assert Agent.objects.filter(pk=agent.pk).exists()


@pytest.mark.parametrize("holder", HOLDERS)
@pytest.mark.parametrize("may_view", [True, False])
def test_a_holder_links_to_its_rows_only_for_a_person_who_may_view_them_and_the_link_opens_only_the_rows_of_the_kind(
    holder, may_view
):
    _model, label, make, permission, list_name = HOLDERS[holder]
    kind = KindOfWork.objects.create(name="Pay")
    make(kind, 2)
    make(KindOfWork.objects.create(name="Other"), 1)
    codenames = (*KIND_DELETE, permission) if may_view else KIND_DELETE
    client = client_of(staff("keeper", codenames=codenames))

    page = client.get(_delete_url("kindofwork", kind.pk))

    assert f"{label}: 2" in page.content.decode()
    list_url = reverse(f"admin:{list_name}")
    assert (list_url in page.content.decode()) is may_view
    if may_view:
        href = page.content.decode().split(f'<a href="{list_url}?', 1)[1]
        query = href.split('"', 1)[0].replace("&amp;", "&")
        opened = client.get(f"{list_url}?{query}")
        assert opened.status_code == 200
        assert opened.context["cl"].result_count == 2


def test_the_agent_page_links_to_the_lists_filtered_on_the_agent_for_a_person_who_may_view_them():
    _held_by_calls(None, 2)
    agent = Agent.objects.get()
    other = make_agent("other")
    session = AgentSession.objects.create(agent=other, reference="session-9")
    Call.objects.filter(pk=Call.objects.last().pk).update(agent=other, session=session)
    client = client_of(
        staff(
            "keeper",
            codenames=("delete_agent", "view_agent", "view_call", "view_agentsession"),
        )
    )

    page = client.get(_delete_url("agent", agent.pk)).content.decode()

    for name in ("call", "agentsession"):
        link = reverse(f"admin:reststroke_{name}_changelist")
        query = page.split(f'<a href="{link}?', 1)[1].split('"', 1)[0]
        opened = client.get(f"{link}?{query.replace('&amp;', '&')}")
        assert opened.status_code == 200
        assert opened.context["cl"].result_count == 1


def test_the_number_of_queries_of_the_page_does_not_grow_with_the_number_of_calls(
    client,
):
    client.force_login(superuser("boss"))
    counts = []
    for number in (1, 20):
        kind = KindOfWork.objects.create(name=f"Pay {number}")
        _held_by_calls(kind, number)
        with CaptureQueriesContext(connection) as queries:
            page = client.get(_delete_url("kindofwork", kind.pk))
        assert f"Calls: {number}" in page.content.decode()
        reads = [
            q["sql"]
            for q in queries.captured_queries
            if '"reststroke_call"' in q["sql"]
        ]
        assert reads
        assert all(sql.startswith("SELECT COUNT(*)") for sql in reads)
        counts.append(len(queries))

    assert counts[0] == counts[1]


def test_an_agent_that_nothing_holds_still_says_that_a_right_to_delete_is_missing_and_the_post_is_refused(
    client,
):
    agent = make_agent()
    AgentToolRight.objects.create(agent=agent, tool=search_tool())
    client.force_login(staff("keeper", codenames=("delete_agent", "view_agent")))

    page = client.get(_delete_url("agent", agent.pk))
    posted = client.post(_delete_url("agent", agent.pk), {"post": "yes"})

    assert MISSING in page.content.decode()
    assert posted.status_code == 403
    assert Agent.objects.filter(pk=agent.pk).exists()


def test_the_rule_list_filters_on_the_kind_of_the_waiting_text_and_offers_no_empty_choice(
    client,
):
    kind = KindOfWork.objects.create(name="Pay")
    _held_by_waiting_texts(kind, 1)
    _held_by_waiting_texts(KindOfWork.objects.create(name="Fetch"), 1)
    client.force_login(superuser("boss"))

    page = client.get(reverse("admin:reststroke_rule_changelist")).content.decode()

    assert "kind of work waiting" in page
    assert "No kind" not in page
