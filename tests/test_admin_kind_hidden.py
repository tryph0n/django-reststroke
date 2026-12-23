"""The admin shows the name of a kind of work in visible form (#719)."""

import re

import pytest
from django.urls import reverse
from rules import propose, rule_in_force
from tools import RULE_PERMISSIONS, client_of, search_tool, staff

from reststroke.models import KindOfWork, RuleVersion

pytestmark = pytest.mark.django_db

NAME = "k\u202eb"
ESCAPE = "k\\u202eb"


def without_inputs(page):
    """Return ``page`` without its input elements, which hold the raw text."""
    return re.sub(r"<input[^>]*>", "", page)


@pytest.fixture
def rule():
    """Return a rule whose text in force and waiting text both name the kind."""
    kind = KindOfWork.objects.create(name=NAME)
    tool = search_tool()
    tool.kind = kind
    tool.save(update_fields=["kind"])
    rule = rule_in_force(tool, kind=kind)
    propose(rule, staff("writer", RULE_PERMISSIONS, right_on=tool), kind=kind)
    return rule


def pages(rule):
    version = RuleVersion.objects.get(rule=str(rule.pk))
    return [
        reverse("admin:reststroke_tool_changelist"),
        reverse("admin:reststroke_call_changelist"),
        reverse("admin:reststroke_rule_changelist"),
        reverse("admin:reststroke_rule_add"),
        reverse("admin:reststroke_rule_change", args=[rule.pk]),
        reverse("admin:reststroke_rule_activate", args=[rule.pk]),
        reverse("admin:reststroke_ruleversion_changelist"),
        reverse("admin:reststroke_ruleversion_change", args=[version.pk]),
    ]


def test_each_place_of_the_admin_that_shows_a_kind_name_shows_it_in_visible_form(
    admin_client, rule
):
    for url in pages(rule):
        page = admin_client.get(url).text
        assert "\u202e" not in without_inputs(page), url
        assert ESCAPE in page, url


def test_a_person_who_may_only_view_a_rule_reads_its_kind_in_visible_form(rule):
    reader = client_of(staff("reader", ("view_rule",), right_on=rule.tool))

    page = reader.get(reverse("admin:reststroke_rule_change", args=[rule.pk])).text

    assert "\u202e" not in without_inputs(page)
    assert page.count(ESCAPE) >= 2
