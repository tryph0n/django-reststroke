"""A person with the right stops the agent of a call from the inbox."""

import re

import pytest
from agents import agent_key, make_agent
from arrival_requests import arrival_body, post_body
from django.contrib.auth.models import Permission
from django.urls import reverse
from django.utils.translation import override
from inbox_helpers import arrive, url
from requesters import make_known
from tools import client_of, person, search_tool, superuser

from reststroke.models import Agent, AgentStateEntry, AuditEntry
from reststroke.statuses import CallStatus
from reststroke.utils.codes import AGENT_DISABLED

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def call(tool):
    make_known(tool, call_right=False)
    return arrive()


def stopper(tool=None, perm=True):
    """A person who may decide the calls to ``tool`` and, with ``perm``, stop agents."""
    user = person("stopper", tool)
    if perm:
        user.user_permissions.add(Permission.objects.get(codename="stop_agent"))
    return user


def assert_nothing_changed(call):
    call.refresh_from_db()
    assert call.agent.is_active
    assert call.status == CallStatus.PENDING
    assert not AgentStateEntry.objects.exists()
    assert not AuditEntry.objects.filter(call=call).exclude(reason_code="").exists()


def test_the_person_confirms_the_stop_and_the_agent_and_its_open_calls_stop(tool, call):
    user = stopper(tool)
    client = client_of(user, enforce_csrf_checks=True)
    other = make_agent("other")
    page = client.get(url("decision", call))
    assert url("stop_agent", call) in page.content.decode()

    confirm = client.get(url("stop_agent", call))
    assert confirm.status_code == 200
    assert f'action="{url("stop_agent", call)}"' in confirm.content.decode()
    assert_nothing_changed(call)

    token = client.cookies["csrftoken"].value
    response = client.post(
        url("stop_agent", call),
        {"csrfmiddlewaretoken": token, "agent": other.pk},
        follow=True,
    )

    assert response.redirect_chain == [(url("decision", call), 302)]
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert call.audit_entries.get(reason_code=AGENT_DISABLED)
    assert list(Agent.objects.order_by("name").values_list("name", "is_active")) == [
        ("assistant", False),
        ("other", True),
    ]
    [entry] = AgentStateEntry.objects.all()
    assert (entry.agent_name, entry.is_active, entry.actor) == (
        "assistant",
        False,
        user,
    )
    refused = post_body(arrival_body(agent_key=agent_key("assistant")))
    assert refused.json()["reason"] == AGENT_DISABLED


def test_the_page_names_what_a_stop_refuses_and_counts_no_call(tool, call):
    client = client_of(stopper(tool))

    def shown():
        with override("en"):
            page = client.get(url("stop_agent", call)).content.decode()
        # The tab "To decide" counts the calls of the reader, not of the agent.
        page = page[page.index("<main") :]
        return re.sub(r'name="csrfmiddlewaretoken" value="[^"]*"', "", page)

    one_call = shown()
    arrive()
    arrive()

    assert shown() == one_call
    for text in (
        "Its open calls are refused.",
        "the calls that you cannot see",
        "the accepted calls that did not leave",
        "The refusals are final.",
        "Every new call is refused at entry.",
        "Only an administrator can start it again.",
    ):
        assert text in one_call


def test_the_page_shows_the_purpose_of_the_agent_and_a_hidden_character(tool, call):
    Agent.objects.filter(pk=call.agent_id).update(purpose="Answers\u202e customers.")

    page = client_of(stopper(tool)).get(url("stop_agent", call)).content.decode()

    assert 'Answers<span class="reststroke-escape">\\u202e</span> customers.' in page


def test_the_message_after_the_stop_counts_no_call(tool, call):
    client = client_of(stopper(tool))

    with override("en"):
        page = client.post(url("stop_agent", call), follow=True).content.decode()

    assert "The agent assistant is stopped. Its open calls are refused." in page


def test_the_stop_keeps_the_kind_of_work_chosen_in_the_list(tool, call):
    client = client_of(stopper(tool))
    kept = "?kind=none"

    page = client.get(url("decision", call) + kept)
    confirm = client.get(url("stop_agent", call) + kept)
    stopped = client.post(url("stop_agent", call) + kept)

    assert f'href="{url("stop_agent", call)}{kept}"' in page.content.decode()
    assert f'action="{url("stop_agent", call)}{kept}"' in confirm.content.decode()
    assert stopped.url == url("decision", call) + kept


def test_a_stopped_agent_gets_no_link_and_no_second_stop(tool, call):
    user = stopper(tool)
    client = client_of(user)
    client.post(url("stop_agent", call))
    assert AgentStateEntry.objects.count() == 1

    page = client.get(url("decision", call))
    confirm = client.get(url("stop_agent", call))
    again = client.post(url("stop_agent", call))

    assert url("stop_agent", call) not in page.content.decode()
    assert [confirm.status_code, again.status_code] == [302, 302]
    assert AgentStateEntry.objects.count() == 1


def test_the_link_is_not_on_the_admin_page_of_the_call(tool, call):
    admin = client_of(superuser("admin"))

    page = admin.get(reverse("admin:reststroke_call_change", args=[call.pk]))

    assert page.status_code == 200
    assert "stop-agent" not in page.content.decode()


def test_a_person_with_no_permission_to_stop_sees_no_link(tool, call):
    client = client_of(stopper(tool, perm=False))

    page = client.get(url("decision", call))

    assert page.status_code == 200
    assert url("stop_agent", call) not in page.content.decode()


@pytest.mark.parametrize("case", ["no-permission", "no-right-to-decide", "no-call"])
def test_a_person_without_the_right_or_for_no_call_gets_the_not_found_response(
    tool, call, case
):
    decides = None if case == "no-right-to-decide" else tool
    client = client_of(stopper(decides, perm=case != "no-permission"))
    where = (
        reverse("reststroke_inbox:stop_agent", args=[call.pk + 1000])
        if case == "no-call"
        else url("stop_agent", call)
    )

    page = client.get(where)
    posted = client.post(where)

    assert [page.status_code, posted.status_code] == [404, 404]
    assert_nothing_changed(call)
