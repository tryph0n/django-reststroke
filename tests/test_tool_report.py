import json
import logging

import pytest
from declarations import OPEN
from django.urls import reverse
from gate_keys import gate_client
from tools import reviewed_tool

from reststroke.models import Tool
from reststroke.utils.depth import MAX_DEPTH

pytestmark = pytest.mark.django_db

SERVED = {"description": "Finds a text.", "inputSchema": {"type": "object"}}
CHANGED = {"name": "search", "description": "Sends a text."}


def report(body, content_type="application/json"):
    return gate_client().post(
        reverse("reststroke:tools"),
        body if isinstance(body, str) else json.dumps(body),
        content_type=content_type,
    )


def deep(levels):
    value = {}
    for _ in range(levels):
        value = {"x": value}
    return value


@pytest.mark.parametrize(
    ("served", "to_review"),
    [
        (SERVED, False),
        ({**SERVED, "description": "Sends a text."}, True),
    ],
    ids=["same", "description"],
)
def test_a_report_stores_the_served_definition_of_each_known_tool(served, to_review):
    docs = reviewed_tool(
        server="docs", name="search", arguments=OPEN, definition=SERVED
    )
    web = reviewed_tool(server="web", name="search", arguments=OPEN, definition=SERVED)
    tools = [{"name": "search", **served}, {"name": "unknown", **served}]

    response = report({"server": "docs", "tools": tools})

    assert (response.status_code, response.json()) == (200, {})
    docs.refresh_from_db()
    web.refresh_from_db()
    assert (docs.definition, docs.to_review) == (served, to_review)
    assert (web.definition, web.to_review) == (SERVED, False)
    assert not Tool.objects.filter(name="unknown").exists()


def field(name):
    return 400, {"error": "invalid_field", "field": name}


GOOD = {"server": "docs", "tools": [CHANGED]}
JSON = "application/json"
INVALID_JSON = (400, {"error": "invalid_json"})
INVALID_CHARACTER = (400, {"error": "invalid_character"})


@pytest.fixture
def known():
    """Two reviewed tools of the server docs, and one of the server web."""
    return [
        reviewed_tool(server=server, name=name, arguments=OPEN, definition=SERVED)
        for server, name in (("docs", "search"), ("docs", "fetch"), ("web", "search"))
    ]


def states(tools):
    for tool in tools:
        tool.refresh_from_db()
    return [
        (tool.definition, tool.reviewed_fingerprint, tool.to_review) for tool in tools
    ]


def forget_lines(caplog):
    return [
        (record.levelno, record.getMessage())
        for record in caplog.records
        if record.name == "reststroke.definitions"
    ]


def assert_forgotten(known, caplog, code):
    docs_search, docs_fetch, web_search = known
    assert states([docs_search, docs_fetch]) == [({}, "", True)] * 2
    web_search.refresh_from_db()
    assert (web_search.definition, web_search.to_review) == (SERVED, False)
    [(level, line)] = forget_lines(caplog)
    assert level == logging.WARNING
    assert "server='docs'" in line
    assert f"code={code}" in line


def assert_unchanged(known, caplog):
    assert [(definition, to_review) for definition, _, to_review in states(known)] == [
        (SERVED, False)
    ] * len(known)
    assert forget_lines(caplog) == []


@pytest.mark.parametrize(
    ("body", "answer"),
    [
        ({**GOOD, "tools": {"search": CHANGED}}, field("tools")),
        ({**GOOD, "tools": [CHANGED, "web"]}, field("tools")),
        ({**GOOD, "tools": [CHANGED, {"title": "x"}]}, field("tools")),
        ({**GOOD, "tools": [CHANGED, {"name": ""}]}, field("tools")),
        ({**GOOD, "tools": [CHANGED, CHANGED]}, field("tools")),
        (
            {**GOOD, "tools": [{**CHANGED, "inputSchema": deep(MAX_DEPTH)}]},
            field("tools"),
        ),
        ({**GOOD, "tools": [{**CHANGED, "title": "a\x00b"}]}, INVALID_CHARACTER),
    ],
    ids=[
        "tools-not-a-list",
        "tool-not-an-object",
        "no-name",
        "empty-name",
        "same-name-twice",
        "too-deep",
        "unstorable",
    ],
)
def test_a_refused_report_forgets_each_tool_of_its_server(known, caplog, body, answer):
    response = report(body)

    assert (response.status_code, response.json()) == answer
    assert_forgotten(known, caplog, answer[1]["error"])


@pytest.mark.parametrize(
    ("body", "content_type", "answer"),
    [
        (GOOD, "text/plain", (415, {"error": "unsupported_media_type"})),
        ("not json", JSON, INVALID_JSON),
        ([CHANGED], JSON, INVALID_JSON),
        ({"tools": [CHANGED]}, JSON, field("server")),
        ({**GOOD, "server": ""}, JSON, field("server")),
        ({"server": "docs\x00", "tools": {"search": CHANGED}}, JSON, field("tools")),
        (
            {"server": "docs\x00", "tools": [{**CHANGED, "title": "a\x00b"}]},
            JSON,
            INVALID_CHARACTER,
        ),
    ],
    ids=[
        "media-type",
        "not-json",
        "not-an-object",
        "no-server",
        "empty-server",
        "unstorable-server-bad-tools",
        "unstorable-server-unstorable-tool",
    ],
)
def test_a_refusal_with_no_storable_server_changes_no_tool(
    known, caplog, body, content_type, answer
):
    response = report(body, content_type)

    assert (response.status_code, response.json()) == answer
    assert_unchanged(known, caplog)


NOTICE = {"server": "docs", "code": "status_400"}


def notice(body, content_type=JSON):
    return gate_client().post(
        reverse("reststroke:tools_refused"),
        body if isinstance(body, str) else json.dumps(body),
        content_type=content_type,
    )


@pytest.mark.parametrize(
    ("body", "content_type", "answer"),
    [
        (NOTICE, JSON, (200, {})),
        ({**NOTICE, "code": "c" * 64}, JSON, (200, {})),
        (NOTICE, "text/plain", (415, {"error": "unsupported_media_type"})),
        ("not json", JSON, INVALID_JSON),
        ([NOTICE], JSON, INVALID_JSON),
        ({"code": "status_400"}, JSON, field("server")),
        ({**NOTICE, "server": ["docs"]}, JSON, field("server")),
        ({**NOTICE, "server": ""}, JSON, field("server")),
        ({"server": "docs"}, JSON, field("code")),
        ({**NOTICE, "code": 400}, JSON, field("code")),
        ({**NOTICE, "code": ""}, JSON, field("code")),
        ({**NOTICE, "code": "c" * 65}, JSON, field("code")),
        ({**NOTICE, "code": "status_400\n"}, JSON, field("code")),
        ({**NOTICE, "server": "docs\x00"}, JSON, INVALID_CHARACTER),
    ],
    ids=[
        "valid",
        "code-64-long",
        "media-type",
        "not-json",
        "not-an-object",
        "no-server",
        "server-not-a-string",
        "empty-server",
        "no-code",
        "code-not-a-string",
        "empty-code",
        "code-65-long",
        "code-outside-the-pattern",
        "unstorable-server",
    ],
)
def test_a_notice_forgets_each_tool_of_its_server_and_a_bad_one_changes_nothing(
    known, caplog, body, content_type, answer
):
    response = notice(body, content_type)

    assert (response.status_code, response.json()) == answer
    if response.status_code == 200:
        assert_forgotten(known, caplog, body["code"])
    else:
        assert_unchanged(known, caplog)


def test_a_second_notice_logs_again_and_the_tools_stay_forgotten(known, caplog):
    answers = [notice(NOTICE).status_code for _ in range(2)]

    assert answers == [200, 200]
    assert len(forget_lines(caplog)) == 2
    assert states(known[:2]) == [({}, "", True)] * 2


def test_a_reviewed_tool_with_a_large_number_stays_reviewed_after_a_second_report():
    tool = reviewed_tool(server="docs", name="search", arguments=OPEN)
    body = '{"server": "docs", "tools": [{"name": "search", "maximum": 1e23, "min": 1.5e300}]}'
    report(body)
    tool.refresh_from_db()
    Tool.objects.filter(pk=tool.pk).update(
        reviewed_fingerprint=tool.definition_fingerprint()
    )

    report(body)

    tool.refresh_from_db()
    assert not tool.to_review
