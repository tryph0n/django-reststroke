import json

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
        ({**SERVED, "annotations": {"readOnlyHint": True}}, True),
    ],
    ids=["same", "description", "annotation"],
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


@pytest.mark.parametrize(
    ("body", "content_type", "answer"),
    [
        (GOOD, "text/plain", (415, {"error": "unsupported_media_type"})),
        ("not json", JSON, (400, {"error": "invalid_json"})),
        ([CHANGED], JSON, (400, {"error": "invalid_json"})),
        ({"tools": [CHANGED]}, JSON, field("server")),
        ({**GOOD, "server": ""}, JSON, field("server")),
        ({**GOOD, "tools": {"search": CHANGED}}, JSON, field("tools")),
        ({**GOOD, "tools": [CHANGED, "web"]}, JSON, field("tools")),
        ({**GOOD, "tools": [CHANGED, {"title": "x"}]}, JSON, field("tools")),
        ({**GOOD, "tools": [CHANGED, {"name": ""}]}, JSON, field("tools")),
        ({**GOOD, "tools": [CHANGED, CHANGED]}, JSON, field("tools")),
        (
            {**GOOD, "tools": [{**CHANGED, "inputSchema": deep(MAX_DEPTH)}]},
            JSON,
            field("tools"),
        ),
        (
            {**GOOD, "tools": [{**CHANGED, "title": "a\x00b"}]},
            JSON,
            (400, {"error": "invalid_character"}),
        ),
    ],
    ids=[
        "media-type",
        "not-json",
        "not-an-object",
        "no-server",
        "empty-server",
        "tools-not-a-list",
        "tool-not-an-object",
        "no-name",
        "empty-name",
        "same-name-twice",
        "too-deep",
        "unstorable",
    ],
)
def test_a_report_that_reststroke_cannot_read_changes_nothing(
    body, content_type, answer
):
    tool = reviewed_tool(
        server="docs", name="search", arguments=OPEN, definition=SERVED
    )

    response = report(body, content_type)

    assert (response.status_code, response.json()) == answer
    tool.refresh_from_db()
    assert (tool.definition, tool.to_review) == (SERVED, False)
