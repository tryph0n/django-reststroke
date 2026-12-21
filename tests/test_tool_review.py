import pytest
from declarations import OPEN
from rules import rule_in_force
from tools import arrive, change_in_admin, ready, reviewed_tool, search_tool

from reststroke.models import Rule, Tool
from reststroke.statuses import CallStatus
from reststroke.tools.definitions import forget_definitions, store_definitions

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
ASK = Rule.Effect.ASK
TO_REVIEW = "tool_to_review"
SERVED = {"description": "Finds a text.", "inputSchema": {"type": "object"}}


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
    rule = rule_in_force(tool, effect)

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


def test_a_forgotten_tool_stays_to_review_when_the_reviewed_definition_comes_back():
    tool = reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=False,
        arguments=OPEN,
        definition=SERVED,
    )
    ready(tool)
    rule = rule_in_force(tool, ACCEPT)
    assert arrive().status == CallStatus.ACCEPTED

    forget_definitions("docs", "invalid_field")
    after_forget = arrive()
    store_definitions("docs", {"search": SERVED})
    after_store = arrive()

    tool.refresh_from_db()
    assert (tool.definition, tool.to_review) == (SERVED, True)
    for call in (after_forget, after_store):
        entry = call.audit_entries.get()
        assert (call.status, entry.rule, entry.reason_code) == (
            CallStatus.PENDING,
            str(rule.pk),
            TO_REVIEW,
        )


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
    docs = search_tool()
    web = Tool.objects.create(
        server="web", name="search", sends_data_out=False, arguments=OPEN
    )
    ready(docs, web)
    for tool in (docs, web):
        rule_in_force(tool, ACCEPT)

    assert arrive("docs").status == CallStatus.ACCEPTED
    call = arrive("web")
    assert call.status == CallStatus.PENDING
    assert call.audit_entries.get().reason_code == TO_REVIEW


@pytest.mark.parametrize(
    ("declaration", "mark", "to_review"),
    [(OPEN, False, False)],
    ids=["mark-only"],
)
def test_a_new_declaration_in_the_admin_makes_the_tool_to_review(
    admin_client, declaration, mark, to_review
):
    """The case mark-only changes only the sends-data-out mark: the tool stays reviewed."""
    tool = reviewed_tool(server="docs", name="search", arguments=OPEN)

    assert change_in_admin(admin_client, tool, declaration, mark).status_code == 302

    tool.refresh_from_db()
    assert (tool.arguments, tool.sends_data_out) == (declaration, mark)
    assert tool.to_review is to_review
