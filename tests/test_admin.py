import re

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from reststroke.models import Agent, AgentSession, Call, Decision, Tool
from reststroke.statuses import CallStatus


@pytest.fixture
def call(db):
    agent = Agent.objects.create(name="helper")
    tool = Tool.objects.create(server="docs", name="search")
    requester = get_user_model().objects.create_user("requester")
    session = AgentSession.objects.create(agent=agent, reference="s-1")
    return Call.objects.create(
        agent=agent,
        requester=requester,
        tool=tool,
        tool_name="search",
        server_name="docs",
        arguments={"q": "x"},
        session=session,
        origin_reference="o-1",
        fingerprint="f" * 64,
    )


def _url(model, action, *args):
    return reverse(f"admin:reststroke_{model}_{action}", args=args)


@pytest.fixture
def viewer_client(client, db):
    viewer = get_user_model().objects.create_user("viewer", is_staff=True)
    viewer.user_permissions.set(
        Permission.objects.filter(
            codename__in=["view_call", "view_agentsession"],
            content_type__app_label="reststroke",
        )
    )
    client.force_login(viewer)
    return client


def test_a_superuser_reads_the_lists_and_the_pages_of_calls_and_sessions(
    admin_client, call
):
    for model, obj in (("call", call), ("agentsession", call.session)):
        assert admin_client.get(_url(model, "changelist")).status_code == 200
        assert admin_client.get(_url(model, "change", obj.pk)).status_code == 200


def test_a_superuser_cannot_change_a_call(admin_client, call):
    url = _url("call", "change", call.pk)
    response = admin_client.post(
        url, {"status": CallStatus.REFUSED, "tool_name": "other"}
    )
    assert response.status_code == 403
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert call.tool_name == "search"


def test_a_superuser_cannot_change_a_session(admin_client, call):
    url = _url("agentsession", "change", call.session.pk)
    response = admin_client.post(url, {"agent": call.agent.pk, "reference": "changed"})
    assert response.status_code == 403
    call.session.refresh_from_db()
    assert call.session.reference == "s-1"


def test_the_page_of_a_call_has_no_field_to_edit_and_no_save_or_delete_button(
    admin_client, call
):
    content = admin_client.get(_url("call", "change", call.pk)).content.decode()
    assert 'name="status"' not in content
    assert 'name="tool_name"' not in content
    assert 'name="_save"' not in content
    assert "deletelink" not in content


def test_a_superuser_cannot_delete_a_call_or_a_session(admin_client, call):
    for model, obj in (("call", call), ("agentsession", call.session)):
        url = _url(model, "delete", obj.pk)
        assert admin_client.get(url).status_code == 403
        assert admin_client.post(url, {"post": "yes"}).status_code == 403
    assert Call.objects.filter(pk=call.pk).exists()
    assert AgentSession.objects.filter(pk=call.session.pk).exists()


def test_the_bulk_delete_action_is_missing_and_refused(admin_client, call):
    for model, obj in (("call", call), ("agentsession", call.session)):
        url = _url(model, "changelist")
        page = admin_client.get(url).content.decode()
        assert "delete_selected" not in page
        response = admin_client.post(
            url,
            {"action": "delete_selected", "_selected_action": [obj.pk], "post": "yes"},
        )
        assert response.status_code == 200
    assert Call.objects.filter(pk=call.pk).exists()
    assert AgentSession.objects.filter(pk=call.session.pk).exists()


def test_a_superuser_cannot_add_a_call_or_a_session(admin_client, call):
    for model in ("call", "agentsession"):
        assert admin_client.get(_url(model, "add")).status_code == 403
        assert admin_client.post(_url(model, "add"), {}).status_code == 403
    assert Call.objects.count() == 1
    assert AgentSession.objects.count() == 1


def test_a_call_whose_tool_is_removed_stays_readable(admin_client, call):
    call.tool.delete()
    call.refresh_from_db()
    assert call.tool is None
    changelist = admin_client.get(_url("call", "changelist"))
    assert changelist.status_code == 200
    assert "docs/search" in changelist.content.decode()
    page = admin_client.get(_url("call", "change", call.pk))
    assert page.status_code == 200
    assert "search" in page.content.decode()


def test_a_user_with_only_the_view_permission_reads_but_cannot_change(
    viewer_client, call
):
    assert viewer_client.get(_url("call", "change", call.pk)).status_code == 200
    response = viewer_client.post(
        _url("call", "change", call.pk), {"status": "refused"}
    )
    assert response.status_code == 403
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING


def test_the_search_of_calls_and_sessions_finds_the_right_row(admin_client, call):
    other = Call.objects.create(
        agent=call.agent,
        requester=call.requester,
        tool=None,
        tool_name="fetch",
        server_name="web",
        arguments={},
        session=call.session,
        origin_reference="o-2",
        fingerprint="e" * 64,
    )
    url = _url("call", "changelist")
    found = admin_client.get(url, {"q": "search"}).context["cl"].result_list
    assert list(found) == [call]
    found = admin_client.get(url, {"q": "fetch"}).context["cl"].result_list
    assert list(found) == [other]
    call.tool.delete()
    found = admin_client.get(url, {"q": "search"}).context["cl"].result_list
    assert list(found) == [call]

    url = _url("agentsession", "changelist")
    found = admin_client.get(url, {"q": "s-1"}).context["cl"].result_list
    assert list(found) == [call.session]
    found = admin_client.get(url, {"q": "nothing"}).context["cl"].result_list
    assert list(found) == []


def test_the_search_of_calls_finds_a_call_by_its_server_name(admin_client, call):
    other = Call.objects.create(
        agent=call.agent,
        requester=call.requester,
        tool=None,
        tool_name="fetch",
        server_name="web",
        arguments={},
        session=call.session,
        origin_reference="o-2",
        fingerprint="e" * 64,
    )
    url = _url("call", "changelist")
    found = admin_client.get(url, {"q": "docs"}).context["cl"].result_list
    assert list(found) == [call]
    found = admin_client.get(url, {"q": "web"}).context["cl"].result_list
    assert list(found) == [other]


def test_the_page_of_a_call_shows_its_decisions_to_a_viewer(viewer_client, call):
    person = get_user_model().objects.create_user("person")
    Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=person,
        reason="Out of scope",
    )
    Decision.objects.create(call=call, outcome=Decision.Outcome.ACCEPTED, rule="48213")
    content = viewer_client.get(_url("call", "change", call.pk)).content.decode()
    for cell, text in (
        ("field-outcome", "Refusée"),
        ("field-outcome", "Acceptée"),
        ("field-decided_by", "person"),
        ("field-shown_reason", "Out of scope"),
        ("field-cited_rule", "48213"),
    ):
        assert re.search(
            rf'class="{cell}[^"]*">\s*<p>(?:<a [^>]*>)?{text}(?:</a>)?</p>', content
        ), (
            cell,
            text,
        )


def test_the_decisions_of_a_call_cannot_be_edited(admin_client, call):
    person = get_user_model().objects.create_user("person")
    decision = Decision.objects.create(
        call=call,
        outcome=Decision.Outcome.REFUSED,
        decided_by=person,
        reason="Out of scope",
    )
    url = _url("call", "change", call.pk)
    content = admin_client.get(url).content.decode()
    assert 'name="decisions-0-reason"' not in content
    assert 'name="decisions-0-DELETE"' not in content
    assert 'id="decisions-empty"' not in content
    response = admin_client.post(
        url,
        {
            "decisions-TOTAL_FORMS": "1",
            "decisions-INITIAL_FORMS": "1",
            "decisions-MIN_NUM_FORMS": "0",
            "decisions-MAX_NUM_FORMS": "1000",
            "decisions-0-id": decision.pk,
            "decisions-0-call": call.pk,
            "decisions-0-reason": "changed",
        },
    )
    assert response.status_code == 403
    decision.refresh_from_db()
    assert decision.reason == "Out of scope"
