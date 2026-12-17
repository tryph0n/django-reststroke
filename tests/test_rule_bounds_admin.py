import re
from decimal import Decimal

import pytest
from django.test import Client
from django.urls import reverse
from rules import hidden_inputs, rule_form, text_in_force, two_authors, waiting_text
from tools import search_tool

from reststroke.models import Rule

ONE = Decimal(1)
BIG = "99999999999999999999.9999999999"


@pytest.mark.django_db
def test_the_bounds_go_through_the_form_the_pages_and_the_activation_and_a_change_waits():
    tool = search_tool()
    author, second = two_authors()
    client = Client()
    client.force_login(author)
    other = Client()
    other.force_login(second)
    client.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(
            tool,
            "accept",
            "quantity",
            comparison="between",
            lower_bound="1",
            upper_bound=BIG,
        ),
    )
    rule = Rule.objects.get()
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])

    sent = hidden_inputs(other.get(url).text)
    assert sent["lower_bound"] == "1"
    assert sent["upper_bound"] == BIG
    assert other.post(url, sent).status_code == 302

    assert text_in_force(rule)["lower_bound"] == ONE
    assert text_in_force(rule)["upper_bound"] == Decimal(BIG)
    for name in ("rule", "ruleversion"):
        listing = client.get(reverse(f"admin:reststroke_{name}_changelist"))
        assert listing.status_code == 200

    change = client.get(reverse("admin:reststroke_rule_change", args=[rule.pk]))
    assert re.search(
        r'name="waiting_lower_bound"[^>]*value="1"', change.content.decode()
    )
    client.post(
        reverse("admin:reststroke_rule_change", args=[rule.pk]),
        rule_form(
            None,
            "accept",
            "quantity",
            comparison="between",
            lower_bound="1",
            upper_bound="20",
        ),
    )

    assert text_in_force(rule)["upper_bound"] == Decimal(BIG)
    assert waiting_text(rule)["upper_bound"] == Decimal(20)


@pytest.mark.django_db
def test_a_bound_that_is_not_a_number_shows_its_own_error_only():
    author, _ = two_authors()
    client = Client()
    client.force_login(author)

    response = client.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(
            search_tool(),
            "refuse",
            "quantity",
            comparison="at_most",
            upper_bound="10,5",
        ),
    )

    errors = response.context["adminform"].form.errors.as_data()["waiting_upper_bound"]
    assert [error.code for error in errors] == ["invalid"]
    assert Rule.objects.count() == 0
