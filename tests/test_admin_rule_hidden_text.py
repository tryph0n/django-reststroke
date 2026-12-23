"""The admin shows the argument name and the value of a rule in visible form (#719)."""

import re

import pytest
from django.urls import reverse
from rules import hidden_inputs, propose, rule_in_force, text_in_force
from tools import RULE_PERMISSIONS, client_of, search_tool, staff

pytestmark = pytest.mark.django_db

HIDDEN = re.compile("[\u202e\u3164]")
IN_FORCE = {"argument": "q\u202e", "value": "v\u3164"}
WAITING = {"argument": "w\u3164", "value": "x\u202e"}


def without_inputs(page):
    """Return ``page`` without its input elements, which hold the raw text."""
    return re.sub(r"<input[^>]*>", "", page)


@pytest.fixture
def rule():
    tool = search_tool()
    rule = rule_in_force(tool, **IN_FORCE)
    propose(rule, staff("writer", RULE_PERMISSIONS, right_on=tool), **WAITING)
    return rule


IN_FORCE_ESCAPES = ("q\\u202e", "v\\u3164")
WAITING_ESCAPES = ("w\\u3164", "x\\u202e")


@pytest.mark.parametrize(
    ("url_name", "permissions", "escapes"),
    [
        pytest.param(
            "reststroke_rule_changelist", ("view_rule",), IN_FORCE_ESCAPES, id="list"
        ),
        pytest.param(
            "reststroke_rule_change",
            ("view_rule",),
            IN_FORCE_ESCAPES + WAITING_ESCAPES,
            id="page-read-only",
        ),
        pytest.param(
            "reststroke_rule_change",
            RULE_PERMISSIONS,
            IN_FORCE_ESCAPES,
            id="page-editable-waiting-text-in-inputs",
        ),
        pytest.param(
            "reststroke_rule_activate",
            RULE_PERMISSIONS,
            IN_FORCE_ESCAPES + WAITING_ESCAPES,
            id="activation",
        ),
    ],
)
def test_each_page_of_a_rule_shows_its_argument_and_value_in_visible_form(
    rule, url_name, permissions, escapes
):
    reader = staff("reader", permissions, right_on=rule.tool)
    args = [] if url_name.endswith("changelist") else [rule.pk]

    page = client_of(reader).get(reverse(f"admin:{url_name}", args=args)).text

    assert HIDDEN.search(without_inputs(page)) is None
    for escape in escapes:
        assert escape in page


def test_a_waiting_text_with_a_hidden_character_is_activated_as_written(rule):
    reader = client_of(staff("second", RULE_PERMISSIONS, right_on=rule.tool))
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])

    sent = hidden_inputs(reader.get(url).text)
    response = reader.post(url, sent)

    assert response.status_code == 302
    rule.refresh_from_db()
    stored = text_in_force(rule)
    assert (stored["argument"], stored["value"]) == ("w\u3164", "x\u202e")
