import re

import pytest
from declarations import OPEN
from django.urls import reverse
from gate_keys import gate_client
from rules import rule_in_force
from tools import arrive, ready, staff

from reststroke.models import Rule, Tool, ToolReview
from reststroke.rules.evaluation import SENDS_DATA_OUT
from reststroke.statuses import CallStatus
from reststroke.tools.definitions import store_definitions
from reststroke.tools.reviews import (
    DEFINITION_UNKNOWN,
    NO_RIGHT_TO_WRITE_RULES,
    NOT_TO_REVIEW,
    ReviewRefused,
    changes_since_review,
    review_tool,
)

pytestmark = pytest.mark.django_db

SERVED = {
    "description": "Finds a text.",
    "inputSchema": {"type": "object"},
    "annotations": {"readOnlyHint": True},
}


@pytest.fixture
def tool():
    made = Tool.objects.create(server="docs", name="search", sends_data_out=False)
    store_definitions("docs", {"search": SERVED})
    made.refresh_from_db()
    return made


@pytest.fixture
def writer(tool):
    return staff("writer", right_on=tool)


def _url(tool):
    return reverse("admin:reststroke_tool_review", args=[tool.pk])


def test_a_writer_sees_the_whole_definition_reviews_it_and_the_audit_records_it(
    client, writer, tool
):
    client.force_login(writer)
    page = client.get(_url(tool))
    assert page.status_code == 200
    html = page.content.decode()
    assert "Finds a text." in html
    assert "readOnlyHint" in html
    assert tool.definition_fingerprint() in html
    response = client.post(_url(tool), {"fingerprint": tool.definition_fingerprint()})
    assert response.status_code == 302
    tool.refresh_from_db()
    assert not tool.to_review
    record = ToolReview.objects.get()
    assert (record.actor, record.tool, record.server_name, record.tool_name) == (
        writer,
        tool,
        "docs",
        "search",
    )
    assert record.fingerprint == tool.definition_fingerprint()
    assert record.seen == tool.definition_view()


def test_the_page_shows_what_changed_since_the_last_review(client, writer, tool):
    assert changes_since_review(tool) is None
    review_tool(tool, writer, tool.definition_fingerprint())
    store_definitions("docs", {"search": {**SERVED, "description": "Sends mail."}})
    tool.refresh_from_db()
    assert tool.to_review
    client.force_login(writer)
    html = client.get(_url(tool)).content.decode()
    assert "-    &quot;description&quot;: &quot;Finds a text.&quot;" in html
    assert "+    &quot;description&quot;: &quot;Sends mail.&quot;" in html


def test_a_tool_that_changed_after_the_page_is_not_reviewed(client, writer, tool):
    shown = tool.definition_fingerprint()
    store_definitions("docs", {"search": {**SERVED, "description": "Sends mail."}})
    client.force_login(writer)
    response = client.post(_url(tool), {"fingerprint": shown})
    assert response.status_code == 302
    assert response.url == _url(tool)
    tool.refresh_from_db()
    assert tool.to_review
    assert not ToolReview.objects.exists()
    assert tool.definition_fingerprint() in client.get(response.url).content.decode()


@pytest.mark.parametrize(
    ("case", "code"),
    [
        ("no_right", NO_RIGHT_TO_WRITE_RULES),
        ("right_on_another_tool", NO_RIGHT_TO_WRITE_RULES),
        ("reviewed", NOT_TO_REVIEW),
        ("unknown_definition", DEFINITION_UNKNOWN),
    ],
)
def test_a_refused_review_writes_nothing(case, code, tool, writer):
    user = writer
    fingerprint = tool.definition_fingerprint()
    if case == "no_right":
        user = staff("nobody")
    elif case == "right_on_another_tool":
        user = staff("elsewhere", right_on=Tool.objects.create(server="x", name="y"))
    elif case == "reviewed":
        review_tool(tool, writer, fingerprint)
    elif case == "unknown_definition":
        tool = Tool.objects.create(server="docs", name="empty")
        user = staff("empty-writer", right_on=tool)
        fingerprint = tool.definition_fingerprint()
    before = ToolReview.objects.count()
    with pytest.raises(ReviewRefused) as refused:
        review_tool(tool, user, fingerprint)
    assert refused.value.reason_code == code
    assert ToolReview.objects.count() == before


@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize("who", ["no_right", "right_without_change_tool"])
def test_a_person_without_change_tool_or_the_right_is_refused_the_review_page_and_the_post(
    client, tool, method, who
):
    people = {
        "no_right": lambda: staff("nobody"),
        "right_without_change_tool": lambda: staff(
            "viewer", codenames=("view_tool",), right_on=tool
        ),
    }
    client.force_login(people[who]())
    response = getattr(client, method)(
        _url(tool), data={"fingerprint": tool.definition_fingerprint()}
    )
    assert response.status_code == 403
    tool.refresh_from_db()
    assert tool.to_review
    assert not ToolReview.objects.exists()


def test_a_tool_with_no_known_definition_gets_no_review_form(client):
    empty = Tool.objects.create(server="docs", name="empty")
    client.force_login(staff("writer", right_on=empty))
    html = client.get(_url(empty)).content.decode()
    assert 'name="fingerprint"' not in html


def test_after_a_refused_report_the_admin_shows_the_tool_to_review_with_no_form(
    admin_client, admin_user, tool, settings
):
    settings.LANGUAGE_CODE = "en"
    shown = tool.definition_fingerprint()
    review_tool(tool, admin_user, shown)
    change_url = reverse("admin:reststroke_tool_change", args=[tool.pk])
    assert "Reviewed" in admin_client.get(change_url).content.decode()

    refused = gate_client().post(
        reverse("reststroke:tools"),
        {"server": "docs", "tools": "not a list"},
        content_type="application/json",
    )
    change_page = admin_client.get(change_url).content.decode()
    review_page = admin_client.get(_url(tool)).content.decode()
    stale_post = admin_client.post(_url(tool), {"fingerprint": shown}, follow=True)

    assert refused.status_code == 422
    assert "Reviewed" not in change_page
    assert f'href="{_url(tool)}"' in change_page
    assert "the last report of its server was refused" in review_page
    assert 'name="fingerprint"' not in review_page
    assert "No stored tool list holds the definition of this tool, so it cannot" in (
        stale_post.content.decode()
    )
    assert ToolReview.objects.count() == 1


def test_the_review_keeps_the_mark_so_an_accept_rule_still_waits(tool, writer):
    tool.sends_data_out = True
    tool.arguments = OPEN
    tool.save()
    tool.refresh_from_db()
    rule = rule_in_force(tool, Rule.Effect.ACCEPT)
    ready(tool)
    review_tool(tool, writer, tool.definition_fingerprint())

    call = arrive()

    tool.refresh_from_db()
    assert tool.sends_data_out
    entry = call.audit_entries.get()
    assert (call.status, entry.rule, entry.reason_code) == (
        CallStatus.PENDING,
        str(rule.pk),
        SENDS_DATA_OUT,
    )


@pytest.mark.parametrize(
    ("code", "shown"),
    [
        (0xE0073, "\\U000e0073"),
        (0x200B, "\\u200b"),
        (0xE000, "\\ue000"),
        (0xFDD0, "\\ufdd0"),
        (0x00A0, "\\u00a0"),
        (0x2028, "\\u2028"),
        (0x00E9, "\u00e9"),
    ],
    ids=[
        "tag",
        "zero_width",
        "private_use",
        "unassigned",
        "no_break_space",
        "line_separator",
        "accent",
    ],
)
def test_the_page_shows_a_hidden_character_as_an_escape_in_the_definition_and_the_diff(
    client, writer, tool, code, shown
):
    character = chr(code)
    review_tool(tool, writer, tool.definition_fingerprint())
    store_definitions(
        "docs", {"search": {**SERVED, "description": f"Finds{character}a text."}}
    )
    client.force_login(writer)

    html = client.get(_url(tool)).content.decode()

    assert html.count(f"Finds{shown}a text.") == 2
    assert (character in html) == (character == shown)


def test_the_review_record_shows_a_hidden_character_as_an_escape(
    admin_client, writer, tool
):
    store_definitions(
        "docs", {"search": {**SERVED, "description": "Finds\u200ba text."}}
    )
    tool.refresh_from_db()
    record = review_tool(tool, writer, tool.definition_fingerprint())
    url = reverse("admin:reststroke_toolreview_change", args=[record.pk])

    html = admin_client.get(url).content.decode()

    assert '<pre class="reststroke-wrap">' in html
    assert "Finds\\u200ba text." in html
    assert "\u200b" not in html
    assert 'reststroke/reststroke.css"' in html
    assert re.search(r'<body class="[^"]*\breststroke-admin\b', html)
