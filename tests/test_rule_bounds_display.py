import re
from decimal import Decimal

import pytest
from django.urls import reverse
from rules import rule_in_force, waiting_rule
from tools import search_tool, staff

from reststroke.models import Rule, RuleVersion

pytestmark = pytest.mark.django_db

LONG = "12345678901234567890.1234567891"


@pytest.fixture
def tool():
    return search_tool()


def padded(stored):
    """Return the text of a bound with the 10 decimals of its column, in French."""
    return f"{Decimal(stored):.10f}".replace(".", ",")


def has_cell(content, text):
    return re.search(rf">\s*{re.escape(text)}\s*<", content) is not None


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        ("20", "20"),
        ("20.5", "20,5"),
        ("0", "0"),
        ("0.0000000001", "0,0000000001"),
        ("100", "100"),
        (LONG, LONG.replace(".", ",")),
    ],
)
def test_the_lists_and_pages_of_rules_show_a_bound_with_no_zeros_at_the_end(
    admin_client, tool, stored, shown
):
    bounds = {"lower_bound": Decimal(stored), "upper_bound": Decimal(stored)}
    rule = rule_in_force(
        tool, Rule.Effect.ASK, comparison=Rule.Comparison.BETWEEN, **bounds
    )
    waiting_rule(
        tool, effect=Rule.Effect.ASK, comparison=Rule.Comparison.BETWEEN, **bounds
    )
    version = RuleVersion.objects.get(rule=str(rule.pk))
    pages = [
        reverse("admin:reststroke_rule_changelist"),
        reverse("admin:reststroke_rule_change", args=[rule.pk]),
        reverse("admin:reststroke_ruleversion_changelist"),
        reverse("admin:reststroke_ruleversion_change", args=[version.pk]),
    ]
    for url in pages:
        content = admin_client.get(url).content.decode()
        assert has_cell(content, shown), url
        if padded(stored) != shown:
            assert padded(stored) not in content, url
    assert content.count("Borne basse") == 1
    assert content.count("Borne haute") == 1


def test_the_waiting_text_that_the_person_cannot_edit_shows_the_same(client, tool):
    rule = waiting_rule(
        tool,
        effect=Rule.Effect.ASK,
        comparison=Rule.Comparison.AT_LEAST,
        lower_bound=Decimal("20.5"),
    )
    client.force_login(staff("reader", ("view_rule",)))
    content = client.get(
        reverse("admin:reststroke_rule_change", args=[rule.pk])
    ).content.decode()
    assert has_cell(content, "20,5")
    assert padded("20.5") not in content


def test_an_empty_bound_shows_as_today_and_the_columns_still_sort(admin_client, tool):
    for lower in ("20", "3", None):
        rule_in_force(
            tool,
            Rule.Effect.ASK,
            comparison=Rule.Comparison.AT_LEAST,
            lower_bound=None if lower is None else Decimal(lower),
        )
    versions = reverse("admin:reststroke_ruleversion_changelist")
    response = admin_client.get(versions)
    columns = list(response.context["cl"].list_display)
    assert has_cell(response.content.decode(), "-")
    position = columns.index("shown_lower_bound")
    result = admin_client.get(versions, {"o": str(position)}).context["cl"]
    numbers = [v.lower_bound for v in result.result_list if v.lower_bound is not None]
    assert numbers == [Decimal(3), Decimal(20)]
    rules = reverse("admin:reststroke_rule_changelist")
    position = list(admin_client.get(rules).context["cl"].list_display).index(
        "in_force_lower_bound"
    )
    result = admin_client.get(rules, {"o": f"-{position}"}).context["cl"]
    numbers = [
        r.in_force.lower_bound
        for r in result.result_list
        if r.in_force.lower_bound is not None
    ]
    assert numbers == [Decimal(20), Decimal(3)]
