"""The link "Open rule" of the decision page of the inbox: who gets it."""

from urllib.parse import unquote

import pytest
from django.test.utils import override_script_prefix
from inbox_helpers import arrive, url
from requesters import make_known
from rules import rule_in_force
from tools import allow_decisions, client_of, search_tool, staff

from reststroke.models import AuditEntry, Rule
from reststroke.rules.evaluation import SENDS_DATA_OUT
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

DEFAULT_SITE = "testproject.urls"
HOST_SITE = "inbox_host_admin_urls"
ACCENT = "inbox_accent_admin_urls"
NO_ADMIN = "inbox_no_sign_out_urls"
FOREIGN_VIEW = "inbox_foreign_admin_logout_urls"
HIDING_SITE = "inbox_hiding_admin_urls"


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def rule(tool):
    return rule_in_force(tool, Rule.Effect.ASK)


@pytest.fixture
def held_call(tool, rule):
    """A pending call that the rule holds."""
    make_known(tool, call_right=False)
    call = arrive()
    AuditEntry.objects.create(
        call=call,
        old_status="",
        new_status=CallStatus.PENDING,
        rule=str(rule.pk),
        reason_code=SENDS_DATA_OUT,
    )
    return call


def decider(tool, is_staff=True, codenames=("view_rule",)):
    user = staff("decider", codenames)
    user.is_staff = is_staff
    user.save()
    allow_decisions(user, tool)
    return user


def wsgi_string(text):
    """Return ``text`` as WSGI gives it: the UTF-8 bytes read as Latin-1."""
    return text.encode().decode("latin-1")


def decision_page(user, call, script_name=""):
    """Get the decision page, as a host that serves the pages under ``script_name`` does."""
    path = unquote(url("decision", call)).removeprefix(script_name)
    response = client_of(user).get(path, SCRIPT_NAME=wsgi_string(script_name))
    assert response.status_code == 200
    return response


def has_link(response, rule):
    return f"Open rule {rule.pk}" in response.content.decode()


@pytest.mark.parametrize(
    "conf", [DEFAULT_SITE, HOST_SITE, ACCENT], ids=["default", "host site", "accent"]
)
def test_a_staff_person_who_may_view_the_rules_gets_a_link_that_opens_the_rule(
    settings, tool, rule, held_call, conf
):
    settings.ROOT_URLCONF = conf
    user = decider(tool)

    response = decision_page(user, held_call)

    link = response.context["rule_url"]
    assert has_link(response, rule)
    assert f'href="{link}"' in response.content.decode()
    assert client_of(user).get(link).status_code == 200


@pytest.mark.parametrize("prefix", ["/app", "/appé"], ids=["plain", "accent"])
def test_under_a_path_prefix_the_link_carries_it_and_opens_the_rule(
    tool, rule, held_call, prefix
):
    user = decider(tool)

    with override_script_prefix(prefix + "/"):
        response = decision_page(user, held_call, prefix)
        link = response.context["rule_url"]

        assert unquote(link).startswith(prefix + "/admin/")
        assert has_link(response, rule)
        assert (
            client_of(user)
            .get(unquote(link).removeprefix(prefix), SCRIPT_NAME=wsgi_string(prefix))
            .status_code
            == 200
        )


def test_a_person_who_is_not_staff_gets_the_page_with_no_link(tool, rule, held_call):
    response = decision_page(decider(tool, is_staff=False), held_call)

    assert response.context["rule_url"] == ""
    assert not has_link(response, rule)
    assert response.context["decision_view"].why_it_waits in response.content.decode()


@pytest.mark.parametrize(
    "conf",
    [NO_ADMIN, FOREIGN_VIEW, HIDING_SITE],
    ids=["no admin", "no model admin", "hidden"],
)
def test_a_host_whose_admin_gives_no_page_of_the_rule_gets_the_page_with_no_link(
    settings, tool, rule, held_call, conf
):
    settings.ROOT_URLCONF = conf

    response = decision_page(decider(tool), held_call)

    assert response.context["rule_url"] == ""
    assert not has_link(response, rule)
