import json

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from tools import reviewed_tool

from reststroke.arrivals import receive_call
from reststroke.models import AgentToolRight, CallRight, Rule, Tool
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ASK = Rule.Effect.ASK
TO_REVIEW = "tool_to_review"
SERVED = {"description": "Finds a text.", "inputSchema": {"type": "object"}}


def ready(*tools):
    """Let the agent and the requester make calls to each tool."""
    agent = make_agent()
    group = Group.objects.create(name="callers")
    get_user_model().objects.create_user("requester").groups.add(group)
    for tool in tools:
        AgentToolRight.objects.create(agent=agent, tool=tool)
        CallRight.objects.create(tool=tool, group=group)


def arrive(server="docs"):
    return receive_call(
        agent_key=agent_key("assistant"),
        requester="requester",
        server=server,
        tool="search",
        session_reference="session-1",
        origin_reference=f"origin-{server}",
        arguments={"q": "x"},
    )


@pytest.mark.parametrize(
    ("reviewed", "sends_data_out", "effect", "status", "code"),
    [
        (False, False, ACCEPT, CallStatus.PENDING, TO_REVIEW),
        (False, True, ACCEPT, CallStatus.PENDING, TO_REVIEW),
        (False, False, REFUSE, CallStatus.REFUSED, ""),
        (False, False, ASK, CallStatus.PENDING, ""),
        (True, False, ACCEPT, CallStatus.ACCEPTED, ""),
    ],
)
def test_no_accept_rule_applies_to_a_tool_to_review(
    reviewed, sends_data_out, effect, status, code
):
    make = reviewed_tool if reviewed else Tool.objects.create
    tool = make(
        server="docs", name="search", sends_data_out=sends_data_out, arguments=OPEN
    )
    ready(tool)
    rule = Rule.objects.create(tool=tool, effect=effect)

    call = arrive()

    entry = call.audit_entries.get()
    assert (call.status, entry.rule, entry.reason_code) == (status, str(rule.pk), code)


@pytest.mark.parametrize(
    ("change", "fields"),
    [
        ({"server": "web"}, None),
        ({"name": "find"}, None),
        ({"arguments": {"q": {"type": "string", "max_length": 5}}}, None),
        ({"definition": {**SERVED, "description": "Sends a text."}}, ["definition"]),
    ],
    ids=["server", "name", "declaration", "definition"],
)
def test_any_change_makes_a_reviewed_tool_to_review_also_when_undone(change, fields):
    tool = reviewed_tool(
        server="docs", name="search", arguments=OPEN, definition=SERVED
    )
    assert not tool.to_review
    before = {field: getattr(tool, field) for field in change}

    for values in (change, before):
        for field, value in values.items():
            setattr(tool, field, value)
        tool.save(update_fields=fields)
        tool.refresh_from_db()
        assert {field: getattr(tool, field) for field in values} == values
        assert tool.to_review


def test_a_tool_read_before_a_new_definition_does_not_bring_back_the_old_one():
    tool = reviewed_tool(server="docs", name="search", arguments=OPEN)
    read_before = Tool.objects.get(pk=tool.pk)
    tool.definition = SERVED
    tool.save(update_fields=["definition"])

    read_before.sends_data_out = False
    read_before.save()

    tool.refresh_from_db()
    assert (tool.definition, tool.sends_data_out) == (SERVED, False)
    assert tool.to_review


def test_a_tool_of_the_same_name_on_another_server_is_to_review_on_its_own():
    docs = reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )
    web = Tool.objects.create(
        server="web", name="search", sends_data_out=False, arguments=OPEN
    )
    ready(docs, web)
    for tool in (docs, web):
        Rule.objects.create(tool=tool, effect=ACCEPT)

    assert arrive("docs").status == CallStatus.ACCEPTED
    call = arrive("web")
    assert call.status == CallStatus.PENDING
    assert call.audit_entries.get().reason_code == TO_REVIEW


def change_in_admin(client, tool, declaration, mark):
    data = {"arguments": json.dumps(declaration)}
    if mark:
        data["sends_data_out"] = "on"
    url = reverse("admin:reststroke_tool_change", args=[tool.pk])
    return client.post(url, data)


@pytest.mark.parametrize(
    ("declaration", "mark", "to_review"),
    [(OPEN, False, False), ({"q": {"type": "string"}}, True, True)],
    ids=["mark-only", "declaration"],
)
def test_a_new_declaration_in_the_admin_makes_the_tool_to_review(
    admin_client, declaration, mark, to_review
):
    tool = reviewed_tool(server="docs", name="search", arguments=OPEN)

    assert change_in_admin(admin_client, tool, declaration, mark).status_code == 302

    tool.refresh_from_db()
    assert (tool.arguments, tool.sends_data_out) == (declaration, mark)
    assert tool.to_review is to_review
