"""The kind of work on the text of a rule (#447)."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import connection
from django.db.models import ProtectedError
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rules import (
    activate,
    hidden_inputs,
    propose,
    rule_form,
    rule_in_force,
    text_in_force,
    waiting_rule,
    waiting_text,
)
from tools import search_tool

from reststroke.admin.rules import _ACTIVATION_MESSAGES
from reststroke.models import (
    KindOfWork,
    Rule,
    RuleActivation,
    RuleRight,
    RuleVersion,
    WaitingRuleText,
)
from reststroke.rules.activations import (
    AUTHOR_CANNOT_ACTIVATE,
    TEXT_CHANGED,
    ActivationRefused,
)

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT


@pytest.fixture(autouse=True)
def _english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return search_tool()


def _staff(name, tool):
    user = get_user_model().objects.create_user(name, is_staff=True)
    user.user_permissions.set(
        Permission.objects.filter(
            codename__in=["add_rule", "change_rule", "delete_rule", "view_rule"],
            content_type__app_label="reststroke",
        )
    )
    group = Group.objects.create(name=f"{name}-group")
    RuleRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    return user


@pytest.fixture
def writer(tool):
    return _staff("writer", tool)


@pytest.fixture
def second_writer(tool):
    return _staff("second-writer", tool)


@pytest.fixture
def pay():
    return KindOfWork.objects.create(name="Pay")


@pytest.fixture
def fetch():
    return KindOfWork.objects.create(name="Fetch data")


def _url(action, *args, model="rule"):
    return reverse(f"admin:reststroke_{model}_{action}", args=args)


def _login(user):
    client = Client()
    client.force_login(user)
    return client


def test_a_waiting_kind_shows_on_the_rule_page_and_the_version_keeps_its_kind_until_activation(
    tool, writer, second_writer, pay, fetch
):
    rule = rule_in_force(tool, ACCEPT, kind=fetch)
    client = _login(writer)
    data = rule_form(effect="accept", kind=pay.pk)

    assert client.post(_url("change", rule.pk), data).status_code == 302

    assert waiting_text(rule)["kind"] == pay
    assert text_in_force(rule)["kind"] == fetch
    page = client.get(_url("change", rule.pk)).content.decode()
    assert "Pay" in page
    activate(rule, second_writer)
    assert text_in_force(rule)["kind"] == pay
    assert [v.kind for v in RuleVersion.objects.order_by("number")] == [fetch, pay]


@pytest.mark.parametrize("model", ["rule", "ruleversion"])
def test_the_lists_show_the_kind_with_the_same_queries_for_one_row_and_for_three(
    tool, admin_user, pay, fetch, model
):
    client = _login(admin_user)
    rule_in_force(tool, ACCEPT, kind=pay)
    with CaptureQueriesContext(connection) as one:
        page = client.get(_url("changelist", model=model)).content.decode()
    assert "Pay" in page

    rule_in_force(tool, ACCEPT, kind=fetch)
    rule_in_force(tool, ACCEPT, kind=pay)
    with CaptureQueriesContext(connection) as three:
        page = client.get(_url("changelist", model=model)).content.decode()

    assert "Fetch data" in page
    assert len(three) == len(one)


def test_a_change_of_only_the_kind_waits_for_a_second_person(
    tool, writer, second_writer, pay, fetch
):
    rule = rule_in_force(tool, ACCEPT, kind=fetch)
    client = _login(writer)
    assert (
        client.post(
            _url("change", rule.pk), rule_form(effect="accept", kind=pay.pk)
        ).status_code
        == 302
    )

    with pytest.raises(ActivationRefused) as refused:
        activate(rule, writer)
    assert refused.value.reason_code == AUTHOR_CANNOT_ACTIVATE
    assert RuleVersion.objects.count() == 1

    activate(rule, second_writer)

    newest = RuleVersion.objects.get(number=2)
    assert newest.kind == pay
    assert not WaitingRuleText.objects.exists()


def test_the_activation_page_activates_a_text_with_a_kind_and_a_text_with_none(
    tool, writer, second_writer, pay
):
    with_kind = waiting_rule(tool, writer, kind=pay)
    without_kind = waiting_rule(tool, writer)
    client = _login(second_writer)

    for rule, expected in ((with_kind, pay), (without_kind, None)):
        page = client.get(_url("activate", rule.pk)).content.decode()
        assert client.post(_url("activate", rule.pk), hidden_inputs(page)).status_code
        assert text_in_force(rule)["kind"] == expected
    assert RuleActivation.objects.count() == 2


def test_the_activation_page_shows_the_name_of_the_kind_and_sends_its_pk(
    tool, writer, second_writer, pay
):
    rule = waiting_rule(tool, writer, kind=pay)

    page = _login(second_writer).get(_url("activate", rule.pk)).content.decode()

    assert "<th>kind of work</th><td></td><td>Pay</td>" in page
    assert hidden_inputs(page)["kind"] == str(pay.pk)


def test_the_activation_is_refused_when_the_kind_changed_after_the_page_opened(
    tool, writer, second_writer, pay, fetch
):
    rule = waiting_rule(tool, writer, kind=pay)
    client = _login(second_writer)
    seen = hidden_inputs(client.get(_url("activate", rule.pk)).content.decode())
    propose(rule, writer, kind=fetch)

    response = client.post(_url("activate", rule.pk), seen)

    messages = [str(m) for m in response.wsgi_request._messages]
    assert messages == [str(_ACTIVATION_MESSAGES[TEXT_CHANGED])]
    assert waiting_text(rule)["kind"] == fetch
    assert not RuleVersion.objects.exists()
    assert not RuleActivation.objects.exists()


@pytest.mark.parametrize("holder", ["waiting text", "version"])
def test_a_kind_that_a_text_or_a_version_has_cannot_be_deleted(
    tool, writer, pay, holder
):
    if holder == "waiting text":
        waiting_rule(tool, writer, kind=pay)
    else:
        rule_in_force(tool, ACCEPT, kind=pay)

    with pytest.raises(ProtectedError):
        pay.delete()

    assert KindOfWork.objects.filter(pk=pay.pk).exists()


def test_a_rename_of_the_kind_while_the_activation_page_is_open_does_not_refuse(
    tool, writer, second_writer, pay
):
    rule = waiting_rule(tool, writer, kind=pay)
    client = _login(second_writer)
    seen = hidden_inputs(client.get(_url("activate", rule.pk)).content.decode())
    pay.name = "Pay out"
    pay.save()

    client.post(_url("activate", rule.pk), seen)

    assert text_in_force(rule)["kind"] == pay
