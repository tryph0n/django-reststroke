"""The activation page says in words which lines of the waiting text change."""

import pytest
from django.urls import reverse
from django.utils.translation import gettext
from rules import propose, rule_in_force, text_in_force
from tools import RULE_PERMISSIONS, client_of, search_tool, staff

from reststroke.models import Rule

pytestmark = pytest.mark.django_db

ASK = {"effect": Rule.Effect.ASK, "argument": "query", "value": "été", "level": 0}


def marks_on_activation_page(rule, user):
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])
    page = client_of(user).get(url).text
    assert gettext("Waiting") in page
    return page.count(gettext("This line changes."))


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def writer(tool):
    return staff("writer", RULE_PERMISSIONS, right_on=tool)


@pytest.fixture
def activator(tool):
    return staff("activator", RULE_PERMISSIONS, right_on=tool)


@pytest.mark.parametrize(
    ("change", "marked"),
    [({}, 0), ({"value": "other"}, 1)],
    ids=["no-change", "one-field"],
)
def test_a_line_whose_two_values_differ_says_so_and_an_equal_line_does_not(
    tool, writer, activator, change, marked
):
    rule = rule_in_force(tool, **ASK)
    propose(rule, writer, **{**text_in_force(rule), **change})

    assert marks_on_activation_page(rule, activator) == marked


def test_a_rule_with_no_text_in_force_marks_no_line(tool, writer, activator):
    rule = Rule.objects.create(tool=tool)
    propose(rule, writer, **ASK)

    assert marks_on_activation_page(rule, activator) == 0
