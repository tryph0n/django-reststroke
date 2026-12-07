import re

import pytest
from admin_decisions_helpers import (
    accept_url,
    change_url,
    client_of,
    refuse_url,
    set_entries,
)
from django.urls import reverse

from reststroke.models import Decision, Rule
from reststroke.rules.evaluation import SENDS_DATA_OUT
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


def cite_rule(call, rule_pk, code=""):
    set_entries(call, ("", CallStatus.PENDING, str(rule_pk), code))
    Decision.objects.create(call=call, outcome=Decision.Outcome.ACCEPTED, rule=rule_pk)


def make_rule(tool):
    return Rule.objects.create(
        tool=tool, effect=Rule.Effect.ASK, proposed_effect=Rule.Effect.ASK
    )


def rule_link(rule):
    return reverse("admin:reststroke_rule_change", args=[rule.pk])


def link_text(url, text):
    return re.compile(rf'<a href="{re.escape(url)}">{re.escape(text)}</a>')


@pytest.mark.parametrize("page", ["change", "accept", "refuse"])
def test_a_person_who_may_view_the_rules_reaches_the_cited_rule(
    call, tool, admin_client, page
):
    rule = make_rule(tool)
    cite_rule(call, rule.pk, SENDS_DATA_OUT)
    url = {"change": change_url, "accept": accept_url, "refuse": refuse_url}[page](call)
    content = admin_client.get(url).content.decode()
    expected = str(rule.pk) if page == "change" else f"Ouvrir la règle {rule.pk}"
    assert link_text(rule_link(rule), expected).search(content)
    assert admin_client.get(rule_link(rule)).status_code == 200


@pytest.mark.parametrize("page", ["change", "accept"])
def test_a_person_who_may_not_view_the_rules_gets_no_link(call, tool, decider, page):
    rule = make_rule(tool)
    cite_rule(call, rule.pk, SENDS_DATA_OUT)
    url = {"change": change_url, "accept": accept_url}[page](call)
    content = client_of(decider).get(url).content.decode()
    assert rule_link(rule) not in content
    assert "/rule/" not in content
    if page == "change":
        assert f"<p>{rule.pk}</p>" in content
    else:
        assert f"La règle {rule.pk} accepte" in content


@pytest.mark.parametrize("page", ["change", "accept"])
def test_the_page_of_a_call_opens_when_the_cited_rule_was_deleted(
    call, tool, admin_client, page
):
    rule = make_rule(tool)
    cite_rule(call, rule.pk, SENDS_DATA_OUT)
    url = {"change": change_url, "accept": accept_url}[page](call)
    pk = rule.pk
    rule.delete()
    response = admin_client.get(url)
    assert response.status_code == 200
    content = response.content.decode()
    assert "/rule/" not in content.split('<div id="content"')[1]
    if page == "change":
        assert f"<p>{pk}</p>" in content
    else:
        assert f"La règle {pk} accepte" in content


@pytest.mark.parametrize("page", ["change", "accept"])
def test_a_citation_that_is_not_an_ascii_number_gets_no_link(
    call, tool, admin_client, page
):
    Rule.objects.create(
        pk=12, tool=tool, effect=Rule.Effect.ASK, proposed_effect=Rule.Effect.ASK
    )
    citation = "１２"
    cite_rule(call, citation, SENDS_DATA_OUT)
    url = {"change": change_url, "accept": accept_url}[page](call)
    response = admin_client.get(url)
    assert response.status_code == 200
    content = response.content.decode()
    assert "/rule/" not in content.split('<div id="content"')[1]
    if page == "change":
        assert f"<p>{citation}</p>" in content
    else:
        assert f"La règle {citation} accepte" in content
