import itertools
import re

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client
from django.urls import reverse
from django.utils.html import escape
from gate_keys import gate_client
from tools import reviewed_tool

from reststroke.decision_messages import (
    DECISION_DONE,
)
from reststroke.models import (
    AuditEntry,
    Call,
    Decision,
    DecisionRight,
    OwnCallRight,
)
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
)
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "arguments-7f3a"},
    "session_reference": "session-1",
}
ACCEPTED_MESSAGE = str(DECISION_DONE[Decision.Outcome.ACCEPTED])
REFUSED_MESSAGE = str(DECISION_DONE[Decision.Outcome.REFUSED])
origins = itertools.count(1)


@pytest.fixture
def tool():
    return reviewed_tool(
        server="docs", name="search", sends_data_out=False, arguments=OPEN
    )


@pytest.fixture
def known(tool):
    make_agent()
    return get_user_model().objects.create_user("requester")


def person(name, tool=None):
    """Create a user, with the right to decide the calls to ``tool`` if given."""
    user = get_user_model().objects.create_user(name)
    if tool is not None:
        group = Group.objects.create(name=f"{name}-group")
        DecisionRight.objects.create(tool=tool, group=group)
        user.groups.add(group)
    return user


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def client_of(user, **options):
    client = Client(**options)
    client.force_login(user)
    return client


def arrive(known, **changes):
    response = gate_client().post(
        reverse("reststroke:arrival"),
        {**BODY, "origin_reference": f"origin-{next(origins)}", **changes},
        content_type="application/json",
    )
    assert response.status_code == 201
    assert response.json()["answer"] == "pending"
    return Call.objects.get(pk=response.json()["call"])


@pytest.fixture
def call(known):
    return arrive(known)


def url(name, call):
    return reverse(f"reststroke_inbox:{name}", args=[call.pk])


def form_value(response, name):
    found = re.search(
        rf'name="{name}" value="([0-9a-zA-Z]*)"', response.content.decode()
    )
    assert found
    return found.group(1)


def last_entry(call):
    return AuditEntry.objects.filter(call=call).last()


def assert_untouched(call, entries=0):
    """Check the call is pending, undecided, with ``entries`` refused attempts."""
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    attempts = AuditEntry.objects.filter(call=call).exclude(reason_code="")
    assert attempts.count() == entries


@pytest.mark.parametrize(
    ("name", "data", "status", "message"),
    [
        ("accept", {}, CallStatus.ACCEPTED, ACCEPTED_MESSAGE),
        ("refuse", {"reason": "Out of scope"}, CallStatus.REFUSED, REFUSED_MESSAGE),
    ],
)
def test_a_person_who_may_decide_opens_the_page_and_decides(
    call, decider, name, data, status, message
):
    client = client_of(decider, enforce_csrf_checks=True)
    page = client.get(url("decision", call))
    assert page.status_code == 200
    assert "arguments-7f3a" in page.content.decode()

    response = client.post(
        url(name, call),
        {
            "csrfmiddlewaretoken": form_value(page, "csrfmiddlewaretoken"),
            "fingerprint": form_value(page, "fingerprint"),
            **data,
        },
        follow=True,
    )

    assert response.redirect_chain == [(url("decision", call), 302)]
    assert escape(message) in response.content.decode()
    call.refresh_from_db()
    assert call.status == status
    decision = Decision.objects.get()
    assert (decision.decided_by, decision.reason) == (decider, data.get("reason", ""))


@pytest.mark.parametrize("name", ["accept", "refuse"])
def test_a_get_or_a_post_without_a_csrf_token_changes_nothing(call, decider, name):
    client = client_of(decider, enforce_csrf_checks=True)

    get = client.get(url(name, call))
    post = client.post(
        url(name, call),
        {"fingerprint": call.compute_fingerprint(), "reason": "No"},
    )

    assert get.status_code == 302
    assert post.status_code == 403
    assert_untouched(call)


@pytest.mark.parametrize("login", ["anonymous", "inactive"])
@pytest.mark.parametrize("method", ["get", "post"])
def test_a_person_who_is_not_logged_in_goes_to_the_login_page(
    call, decider, login, method
):
    client = Client()
    if login == "inactive":
        client.force_login(decider)
        decider.is_active = False
        decider.save()

    response = getattr(client, method)(
        url("accept", call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 302
    assert response.url.startswith(reverse("admin:login"))
    assert_untouched(call)


def requester_above_rights(known, tool, decider):
    known.groups.set(decider.groups.all())
    return known


def requester_of_a_reserved_call(known, tool, decider):
    known.groups.set(decider.groups.all())
    OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="own"))
    return known


def person_without_right(known, tool, decider):
    return person("viewer")


@pytest.mark.parametrize(
    ("who", "code", "above"),
    [
        (person_without_right, NO_RIGHT_TO_DECIDE, True),
        (requester_above_rights, OWN_CALL_ABOVE_RIGHTS, True),
        (requester_of_a_reserved_call, OWN_CALL_RESERVED, False),
    ],
)
@pytest.mark.parametrize(
    ("name", "method"),
    [
        ("decision", "get"),
        ("accept", "post"),
        ("refuse", "post"),
    ],
)
def test_a_person_who_may_not_decide_gets_the_response_of_a_missing_call(
    known, tool, decider, who, code, above, name, method
):
    call = arrive(known)
    if not above:
        Call.objects.filter(pk=call.pk).update(rights_class=Call.RightsClass.WITHIN)
    client = client_of(who(known, tool, decider))
    data = {"fingerprint": call.compute_fingerprint(), "reason": "No"}
    missing = Call(pk=call.pk + 1000)

    response = getattr(client, method)(url(name, call), data)
    expected = getattr(client, method)(url(name, missing), data)

    assert response.status_code == expected.status_code == 404
    assert response.content == expected.content
    entries = 1 if method == "post" else 0
    assert_untouched(call, entries=entries)
    if entries:
        assert last_entry(call).reason_code == code
