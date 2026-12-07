import datetime
import itertools
import json
import re

import pytest
from agents import agent_key, make_agent
from declarations import OPEN
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.messages import get_messages
from django.db import connection, connections
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import formats, timezone
from django.utils.html import escape
from gate_keys import gate_client
from tools import reviewed_tool, staff

from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    DEADLINE_PASSED,
    FINGERPRINT_MISMATCH,
    decide,
)
from reststroke.models import (
    AgentSession,
    AuditEntry,
    Call,
    Decision,
    DecisionRight,
    OwnCallRight,
    Rule,
    Tool,
)
from reststroke.pages.decision_view import argument_rows, build_decision_view
from reststroke.rights import (
    NO_RIGHT_TO_DECIDE,
    OWN_CALL_ABOVE_RIGHTS,
    OWN_CALL_RESERVED,
)
from reststroke.rules.evaluation import (
    DAILY_BUDGET_USED_UP,
    RULE_EVALUATION_FAILED,
    SENDS_DATA_OUT,
    TOOL_TO_REVIEW,
)
from reststroke.statuses import CallStatus
from reststroke.utils.depth import MAX_DEPTH

pytestmark = pytest.mark.django_db

BODY = {
    "agent_key": agent_key("assistant"),
    "requester": "requester",
    "server": "docs",
    "tool": "search",
    "arguments": {"query": "arguments-7f3a"},
    "session_reference": "session-1",
}
ACCEPTED_MESSAGE = "L'appel est accepté."
REFUSED_MESSAGE = "L'appel est refusé."
NO_RIGHT_MESSAGE = "Vous ne pouvez pas décider les appels à l'outil de cet appel."
DECIDED_MESSAGE = "Cet appel n'attend plus de décision."
OWN_CALL_RESERVED_MESSAGE = (
    "L'outil de cet appel réserve la décision de son propre appel : "
    "une autre personne doit la prendre."
)
OWN_CALL_ABOVE_RIGHTS_MESSAGE = (
    "Cet appel est arrivé au-delà des droits de son demandeur : "
    "une autre personne doit le décider."
)
DEADLINE_MESSAGE = (
    "La date limite de cet appel est passée : il ne peut pas être accepté, "
    "seulement refusé."
)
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


@pytest.fixture
def decider(tool):
    user = staff("decider", ("view_call",))
    group = Group.objects.create(name="deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    return user


@pytest.fixture
def viewer():
    return staff("viewer", ("view_call",))


def client_of(user):
    client = Client()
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


def page_messages(response):
    return [str(message) for message in get_messages(response.wsgi_request)]


def page_levels(response):
    return [message.level for message in get_messages(response.wsgi_request)]


def page_fingerprint(response):
    found = re.search(
        r'<input type="hidden" name="fingerprint" value="([0-9a-f]*)">',
        response.content.decode(),
    )
    assert found
    return found.group(1)


def accept_url(call):
    return reverse("admin:reststroke_call_accept", args=[call.pk])


def refuse_url(call):
    return reverse("admin:reststroke_call_refuse", args=[call.pk])


def change_url(call):
    return reverse("admin:reststroke_call_change", args=[call.pk])


def last_entry(call):
    return AuditEntry.objects.filter(call=call).last()


def test_a_call_at_the_deepest_allowed_nesting_shows_its_arguments(known, decider):
    deepest = "x"
    for _ in range(MAX_DEPTH - 1):
        deepest = [deepest]
    call = arrive(known, arguments={"query": deepest})

    response = client_of(decider).get(accept_url(call))

    assert response.status_code == 200
    assert response.content.decode().count("[") >= MAX_DEPTH - 1


def test_the_buttons_show_only_to_a_person_who_can_decide_a_waiting_call(
    call, decider, viewer
):
    page = client_of(decider).get(change_url(call)).content.decode()
    assert accept_url(call) in page
    assert refuse_url(call) in page
    page = client_of(viewer).get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) not in page
    Call.objects.filter(pk=call.pk).update(status=CallStatus.REFUSED)
    page = client_of(decider).get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) not in page


def test_the_page_shows_each_field_of_the_fingerprint(known, decider):
    arguments = {"b": "é", "aa": {"z": 1, "yy": [1, 2]}}
    call = arrive(
        known,
        arguments=arguments,
        requester_message="message-4c1d",
        justification="justification-9e2b",
        evidence="evidence-5a7f",
    )
    Call.objects.filter(pk=call.pk).update(
        deadline=datetime.datetime(2036, 3, 14, 22, 30, tzinfo=datetime.UTC)
    )
    call.refresh_from_db()
    Call.objects.filter(pk=call.pk).update(fingerprint=call.compute_fingerprint())
    exact = escape(json.dumps(arguments, ensure_ascii=False, indent=2, sort_keys=True))
    for url in (accept_url(call), refuse_url(call)):
        response = client_of(decider).get(url)
        assert response.status_code == 200
        page = response.content.decode()
        for text in (
            "docs",
            "search",
            "requester",
            "justification-9e2b",
            "evidence-5a7f",
            "14 mars 2036 23:30",
        ):
            assert f"<td>{text}</td>" in page
        assert f"<pre>{exact}</pre>" in page
        assert '<p class="reststroke-message">message-4c1d</p>' in page
        assert "<td>message-4c1d</td>" not in page
        assert page_fingerprint(response) == call.compute_fingerprint()
        assert ('name="reason"' in page) is (url == refuse_url(call))


def test_the_page_escapes_what_the_agent_wrote(known, decider):
    call = arrive(
        known,
        arguments={"q": "<script>alert(1)</script>"},
        justification="<b>x</b>",
        evidence="<img src=x>",
    )
    page = client_of(decider).get(refuse_url(call)).content.decode()
    for raw in ("<script>alert(1)</script>", "<b>x</b>", "<img src=x>"):
        assert raw not in page
        assert escape(raw) in page


def test_a_person_with_the_right_accepts_a_call(call, decider):
    client = client_of(decider)
    fingerprint = page_fingerprint(client.get(accept_url(call)))
    response = client.post(accept_url(call), {"fingerprint": fingerprint})
    assert response.status_code == 302
    assert response.url == change_url(call)
    assert page_messages(response) == [ACCEPTED_MESSAGE]
    assert page_levels(response) == [messages.SUCCESS]
    call.refresh_from_db()
    assert call.status == CallStatus.ACCEPTED
    decision = Decision.objects.get()
    assert decision.outcome == Decision.Outcome.ACCEPTED
    assert decision.decided_by == decider
    assert decision.reason == ""
    assert decision.fingerprint == call.compute_fingerprint()


def test_a_refusal_reason_reaches_the_agent(call, decider):
    client = client_of(decider)
    fingerprint = page_fingerprint(client.get(refuse_url(call)))
    reason = "  Out of scope\n"
    response = client.post(
        refuse_url(call), {"fingerprint": fingerprint, "reason": reason}
    )
    assert page_messages(response) == [REFUSED_MESSAGE]
    assert page_levels(response) == [messages.SUCCESS]
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED
    assert Decision.objects.get().reason == reason
    answer = gate_client().get(reverse("reststroke:answer", args=[call.pk]))
    assert answer.json() == {
        "call": str(call.pk),
        "answer": "no",
        "reason": reason,
    }


REASON_NEEDED_MESSAGE = "Un motif est nécessaire pour refuser un appel."


@pytest.mark.parametrize(
    "data",
    [{}, {"reason": ""}, {"reason": " \n\t "}],
    ids=["missing", "empty", "spaces-only"],
)
def test_a_refusal_without_a_reason_stores_nothing(call, decider, data):
    entries = AuditEntry.objects.count()
    response = client_of(decider).post(
        refuse_url(call), {"fingerprint": call.compute_fingerprint(), **data}
    )
    assert response.url == refuse_url(call)
    assert page_messages(response) == [REASON_NEEDED_MESSAGE]
    assert page_levels(response) == [messages.ERROR]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert AuditEntry.objects.count() == entries


def test_the_refusal_form_warns_where_the_reason_goes(call, decider):
    page = client_of(decider).get(refuse_url(call)).content.decode()
    assert "Attention : reststroke renvoie ce motif à l&#x27;agent" in page
    assert re.search(r'<textarea[^>]*name="reason"[^>]*required', page)


def test_a_call_past_its_deadline_has_only_the_refuse_link(known, decider, settings):
    settings.RESTSTROKE_DEADLINE_SECONDS = 0
    call = arrive(known)
    client = client_of(decider)

    page = client.get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) in page
    response = client.get(accept_url(call))
    assert response.url == change_url(call)
    assert page_messages(response) == [DEADLINE_MESSAGE]

    response = client_of(decider).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.url == change_url(call)
    assert page_messages(response) == [DEADLINE_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert last_entry(call).reason_code == DEADLINE_PASSED


def test_the_accept_page_ignores_a_reason(call, decider):
    response = client_of(decider).post(
        accept_url(call),
        {"fingerprint": call.compute_fingerprint(), "reason": "sneaky"},
    )
    assert page_messages(response) == [ACCEPTED_MESSAGE]
    assert Decision.objects.get().reason == ""


def test_a_decision_concerns_only_its_call(known, decider):
    first = arrive(known, arguments={"query": "first"})
    second = arrive(known, arguments={"query": "second"})
    client = client_of(decider)
    response = client.post(
        accept_url(first), {"fingerprint": second.compute_fingerprint()}
    )
    assert page_messages(response)
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == second.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert last_entry(first).reason_code == FINGERPRINT_MISMATCH
    client.post(accept_url(first), {"fingerprint": first.compute_fingerprint()})
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.status == CallStatus.ACCEPTED
    assert second.status == CallStatus.PENDING
    assert Decision.objects.get().call == first


def test_the_list_of_calls_has_no_bulk_action(call, admin_client):
    response = admin_client.get(reverse("admin:reststroke_call_changelist"))
    assert response.status_code == 200
    assert 'name="action"' not in response.content.decode()


def test_a_reserved_own_call_has_no_link_and_its_post_shows_the_message(
    known, tool, decider
):
    requester = known
    requester.is_staff = True
    requester.save()
    requester.user_permissions.set(Permission.objects.filter(codename="view_call"))
    requester.groups.set(decider.groups.all())
    OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="reserved"))
    call = arrive(requester)
    client = client_of(requester)

    page = client.get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) not in page
    assert client.get(accept_url(call)).status_code == 403

    response = client.post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 302
    assert page_messages(response) == [OWN_CALL_RESERVED_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert last_entry(call).reason_code == OWN_CALL_RESERVED


def test_an_own_call_above_the_rights_has_no_link_and_its_post_shows_the_message(
    known, tool, decider
):
    call = arrive(known)
    assert call.rights_class == Call.RightsClass.ABOVE
    known.is_staff = True
    known.save()
    known.user_permissions.set(Permission.objects.filter(codename="view_call"))
    known.groups.set(decider.groups.all())
    client = client_of(known)

    page = client.get(change_url(call)).content.decode()
    assert accept_url(call) not in page
    assert refuse_url(call) not in page
    assert client.get(accept_url(call)).status_code == 403

    response = client.post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )

    assert response.status_code == 302
    assert page_messages(response) == [OWN_CALL_ABOVE_RIGHTS_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert last_entry(call).reason_code == OWN_CALL_ABOVE_RIGHTS


def test_a_person_without_the_right_cannot_open_the_pages(call, viewer):
    client = client_of(viewer)
    assert client.get(accept_url(call)).status_code == 403
    assert client.get(refuse_url(call)).status_code == 403


def test_a_decision_without_the_right_is_refused_and_audited(call, viewer):
    response = client_of(viewer).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )
    assert response.status_code == 302
    assert response.url == change_url(call)
    assert page_messages(response) == [NO_RIGHT_MESSAGE]
    assert page_levels(response) == [messages.ERROR]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    entry = last_entry(call)
    assert entry.reason_code == NO_RIGHT_TO_DECIDE
    assert entry.actor == viewer


def test_a_refused_decision_stays_audited_with_atomic_requests(
    call, viewer, monkeypatch
):
    monkeypatch.setitem(connections.settings["default"], "ATOMIC_REQUESTS", True)
    response = client_of(viewer).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )
    assert response.status_code == 302
    assert last_entry(call).reason_code == NO_RIGHT_TO_DECIDE


def test_the_pages_need_the_view_permission_of_calls(call, tool):
    user = staff("blind", ())
    group = Group.objects.create(name="blind-deciders")
    DecisionRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    client = client_of(user)
    before = AuditEntry.objects.count()
    for url in (accept_url(call), refuse_url(call)):
        assert client.get(url).status_code == 403
        response = client.post(url, {"fingerprint": call.compute_fingerprint()})
        assert response.status_code == 403
    assert AuditEntry.objects.count() == before
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING


def make_user(kind, tool):
    user = get_user_model().objects.create_user(kind)
    user.user_permissions.set(Permission.objects.filter(codename="view_call"))
    group = Group.objects.create(name=f"{kind}-group")
    DecisionRight.objects.create(tool=tool, group=group)
    user.groups.add(group)
    return user


@pytest.mark.parametrize("kind", ["non-staff"])
@pytest.mark.parametrize("outcome", ["accept", "refuse"])
@pytest.mark.parametrize("method", ["post"])
def test_the_pages_refuse_a_user_without_admin_access(
    call, tool, kind, outcome, method
):
    client = Client()
    client.force_login(make_user(kind, tool))
    url = reverse(f"admin:reststroke_call_{outcome}", args=[call.pk])
    before = AuditEntry.objects.count()
    response = getattr(client, method)(url, {"fingerprint": call.compute_fingerprint()})
    assert response.status_code == 302
    assert reverse("admin:login") in response.url
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert AuditEntry.objects.count() == before


def test_a_decided_call_sends_the_person_back_to_its_page(call, decider):
    Call.objects.filter(pk=call.pk).update(status=CallStatus.REFUSED)
    for url in (accept_url(call), refuse_url(call)):
        response = client_of(decider).get(url)
        assert response.status_code == 302
        assert response.url == change_url(call)
        assert page_messages(response) == [DECIDED_MESSAGE]
        assert page_levels(response) == [messages.ERROR]
    response = client_of(decider).post(
        accept_url(call), {"fingerprint": call.compute_fingerprint()}
    )
    assert response.url == change_url(call)
    assert page_messages(response) == [DECIDED_MESSAGE]
    assert page_levels(response) == [messages.ERROR]
    assert last_entry(call).reason_code == ALREADY_DECIDED
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED


@pytest.mark.parametrize("pk", ["999999"])
def test_an_unknown_call_is_not_found(decider, pk):
    client = client_of(decider)
    for outcome in ("accept", "refuse"):
        url = reverse(f"admin:reststroke_call_{outcome}", args=[pk])
        assert client.get(url).status_code == 404
        assert client.post(url, {"fingerprint": "x"}).status_code == 404


def test_an_unknown_call_is_not_found_before_the_view_permission(tool):
    user = staff("blind", ())
    client = client_of(user)
    for outcome in ("accept", "refuse"):
        url = reverse(f"admin:reststroke_call_{outcome}", args=["999999"])
        assert client.get(url).status_code == 404
        assert client.post(url, {"fingerprint": "x"}).status_code == 404


CHANGED_MESSAGE = (
    "Cet appel a changé depuis son arrivée : il ne peut pas être accepté, "
    "seulement refusé. Relisez-le avant de le refuser."
)


def test_a_call_changed_before_the_decision_can_only_be_refused(call, decider):
    Call.objects.filter(pk=call.pk).update(justification="changed")
    call.refresh_from_db()
    client = client_of(decider)
    response = client.get(accept_url(call))
    assert response.status_code == 302
    assert response.url == refuse_url(call)
    assert page_messages(response) == [CHANGED_MESSAGE]
    assert page_levels(response) == [messages.ERROR]
    page = client.get(response.url)
    assert page.status_code == 200
    fingerprint = page_fingerprint(page)
    assert fingerprint == call.compute_fingerprint()
    assert fingerprint != call.fingerprint
    response = client.post(accept_url(call), {"fingerprint": fingerprint})
    assert response.status_code == 302
    assert response.url == refuse_url(call)
    assert page_messages(response) == [CHANGED_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert last_entry(call).reason_code == FINGERPRINT_MISMATCH
    client.get(response.url)
    response = client.post(
        refuse_url(call), {"fingerprint": fingerprint, "reason": "changed"}
    )
    assert page_messages(response) == [REFUSED_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.REFUSED


NO_FINGERPRINT_MESSAGE = (
    "La décision est arrivée sans l'empreinte de l'appel. Ouvrez l'appel de "
    "nouveau, puis acceptez-le ou refusez-le."
)


@pytest.mark.parametrize("url_of", [accept_url, refuse_url])
@pytest.mark.parametrize("data", [pytest.param({"fingerprint": ""}, id="data1")])
def test_a_decision_without_fingerprint_on_an_unchanged_call_is_refused(
    call, decider, url_of, data
):
    response = client_of(decider).post(url_of(call), {**data, "reason": "reason-1"})
    assert response.status_code == 302
    assert response.url == change_url(call)
    assert page_messages(response) == [NO_FINGERPRINT_MESSAGE]
    assert page_levels(response) == [messages.ERROR]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()
    assert last_entry(call).reason_code == FINGERPRINT_MISMATCH


def test_an_accept_without_fingerprint_on_a_changed_call_keeps_the_changed_message(
    call, decider
):
    Call.objects.filter(pk=call.pk).update(justification="changed")
    response = client_of(decider).post(accept_url(call), {})
    assert response.status_code == 302
    assert response.url == refuse_url(call)
    assert page_messages(response) == [CHANGED_MESSAGE]
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()


WHY_HEADING = "Pourquoi l'appel attend"
WHY_ASKED = "La règle 48213 demande qu'une personne décide."
WHY_FAILED = "La règle 48213 n'a pas pu comparer son argument : une personne décide."
WHY_DATA_OUT = (
    "La règle 48213 accepte cet appel, mais son outil envoie des données "
    "à l'extérieur : une personne décide."
)
WHY_BUDGET = (
    "La règle 48213 accepte cet appel, mais son budget du jour est épuisé : "
    "une personne décide."
)
WHY_TO_REVIEW = (
    "La règle 48213 accepte cet appel, mais personne n'a examiné la définition "
    "actuelle de son outil : une personne décide."
)
WHY_NO_RULE = "Aucune règle ne décide cet appel : une personne décide."
WHY_CHANGED = "L'appel a changé après son acceptation : il attend de nouveau."


def set_entries(call, *entries):
    # The protected manager refuses the delete: clear the arrival entry through the base manager.
    AuditEntry._base_manager.filter(call=call).delete()
    for old_status, new_status, rule, code in entries:
        AuditEntry.objects.create(
            call=call,
            old_status=old_status,
            new_status=new_status,
            rule=rule,
            reason_code=code,
        )


@pytest.mark.parametrize(
    ("rule", "code", "text"),
    [
        ("", "", WHY_NO_RULE),
        ("48213", "", WHY_ASKED),
        ("48213", RULE_EVALUATION_FAILED, WHY_FAILED),
        ("48213", SENDS_DATA_OUT, WHY_DATA_OUT),
        ("48213", DAILY_BUDGET_USED_UP, WHY_BUDGET),
        ("48213", TOOL_TO_REVIEW, WHY_TO_REVIEW),
        ("", FINGERPRINT_MISMATCH, WHY_CHANGED),
        ("", "other_code", "other_code"),
    ],
)
def test_the_page_says_why_the_call_waits(call, admin_client, rule, code, text):
    set_entries(call, ("", CallStatus.PENDING, rule, code))
    content = admin_client.get(refuse_url(call)).content.decode()
    assert WHY_HEADING in content
    assert escape(text) in content


def test_the_reason_comes_from_the_last_entry_that_made_the_call_wait(
    call, admin_client
):
    set_entries(
        call,
        ("", CallStatus.PENDING, "48213", DAILY_BUDGET_USED_UP),
        (CallStatus.PENDING, CallStatus.ACCEPTED, "", ""),
        (CallStatus.ACCEPTED, CallStatus.PENDING, "", FINGERPRINT_MISMATCH),
        (CallStatus.PENDING, CallStatus.PENDING, "", NO_RIGHT_TO_DECIDE),
    )
    content = admin_client.get(refuse_url(call)).content.decode()
    assert escape(WHY_CHANGED) in content
    assert NO_RIGHT_TO_DECIDE not in content
    assert escape(WHY_BUDGET) not in content


def test_a_call_with_no_such_entry_shows_no_reason(call, admin_client):
    set_entries(call)
    response = admin_client.get(refuse_url(call))
    assert response.status_code == 200
    assert WHY_HEADING not in response.content.decode()


def test_two_calls_with_the_same_tool_and_arguments_are_told_apart(known, decider):
    make_agent("second-agent")
    first = arrive(known, session_reference="session-a", origin_reference="origin-a")
    second = arrive(
        known,
        agent_key=agent_key("second-agent"),
        session_reference="session-b",
        origin_reference="origin-b",
    )
    assert first.arguments == second.arguments
    for call, agent, session, origin in (
        (first, "assistant", "session-a", "origin-a"),
        (second, "second-agent", "session-b", "origin-b"),
    ):
        for url in (accept_url(call), refuse_url(call)):
            page = client_of(decider).get(url).content.decode()
            for label, text in (
                ("numéro", str(call.pk)),
                ("agent", agent),
                ("session", session),
                ("référence d’origine", origin),
            ):
                assert f"<tr><th>{label}</th><td>{text}</td></tr>" in page


def test_the_page_escapes_the_references_that_name_the_call(known, decider):
    call = arrive(known, session_reference="<b>s</b>", origin_reference="<i>o</i>")
    page = client_of(decider).get(refuse_url(call)).content.decode()
    for raw in ("<b>s</b>", "<i>o</i>"):
        assert f"<td>{raw}</td>" not in page
        assert f"<td>{escape(raw)}</td>" in page


def set_text(call, field, text):
    if field == "session_reference":
        AgentSession.objects.filter(pk=call.session_id).update(reference=text)
    elif field == "arguments_key":
        Call.objects.filter(pk=call.pk).update(arguments={text: "v"})
    elif field == "arguments_value":
        Call.objects.filter(pk=call.pk).update(arguments={"k": text})
    else:
        Call.objects.filter(pk=call.pk).update(**{field: text})
    call.refresh_from_db()
    Call.objects.filter(pk=call.pk).update(fingerprint=call.compute_fingerprint())


TEXT_FIELDS = (
    "requester_message",
    "justification",
    "evidence",
    "server_name",
    "tool_name",
    "session_reference",
    "origin_reference",
    "arguments_key",
    "arguments_value",
)


@pytest.mark.parametrize("field", TEXT_FIELDS)
def test_each_text_of_the_call_shows_a_hidden_character_as_an_escape(
    field, call, decider
):
    set_text(call, field, "a\u202eb\x7fc\x01d")
    for url in (accept_url(call), refuse_url(call)):
        page = client_of(decider).get(url).content.decode()
        assert "\\\\u0001" not in page
        assert "a\\u202eb\\u007fc\\u0001d" in page
        assert not {"\u202e", "\x7f", "\x01"} & set(page)


@pytest.mark.parametrize("field", ["requester_message", "justification", "evidence"])
def test_a_line_feed_shows_as_a_line_break_and_a_carriage_return_as_an_escape(
    field, call, decider
):
    set_text(call, field, "a\nb\rc")
    page = client_of(decider).get(refuse_url(call)).content.decode()
    assert "a<br>b\\u000dc" in page


def test_a_long_text_is_in_the_page_in_full(call, decider):
    set_text(call, "justification", "x" * 10_000)
    page = client_of(decider).get(accept_url(call)).content.decode()
    assert f"<td>{'x' * 10_000}</td>" in page


@pytest.mark.parametrize(
    ("arguments", "expected"),
    [
        ({"k": "a\nb"}, [("k", "a\nb")]),
        ({"k": ""}, [("k", '""')]),
        (
            {"n": 12.5, "t": True, "z": None},
            [("n", "12.5"), ("t", "true"), ("z", "null")],
        ),
        ({"o": {"z": 1, "a": [1, "é"]}}, [("o", '{"a":[1,"é"],"z":1}')]),
        ({"l": [3, "x"]}, [("l", '[3,"x"]')]),
        ({"b": 1, "a": 2}, [("a", "2"), ("b", "1")]),
        ({"k\u202e": "v\x01"}, [("k\\u202e", "v\\u0001")]),
        ({"a": 1, "a\u200b": 2}, [("a", "1"), ("a\\u200b", "2")]),
        ({"k": "x" * 10_000}, [("k", "x" * 10_000)]),
        ({}, []),
        (None, []),
    ],
    ids=[
        "line-feed",
        "empty-string",
        "scalars",
        "nested-object",
        "list",
        "sorted-keys",
        "hidden-in-key-and-value",
        "keys-told-apart",
        "whole-value",
        "no-argument",
        "null",
    ],
)
def test_the_argument_rows_show_one_row_per_key_with_the_whole_value(
    arguments, expected
):
    assert argument_rows(arguments) == expected


def test_the_arguments_show_as_rows_and_as_the_same_indented_json_as_before(
    known, decider
):
    arguments = {"b": "x\ny", "a": {"z": [1]}, "e": ""}
    call = arrive(known)
    Call.objects.filter(pk=call.pk).update(arguments=arguments)
    call.refresh_from_db()
    Call.objects.filter(pk=call.pk).update(fingerprint=call.compute_fingerprint())
    expected = escape(
        json.dumps(arguments, ensure_ascii=False, indent=2, sort_keys=True)
    )
    for url in (accept_url(call), refuse_url(call)):
        page = client_of(decider).get(url).content.decode()
        assert "<summary>Arguments en JSON indenté</summary>" in page
        details = page.partition("<details>")[2].partition("</details>")[0]
        assert f"<pre>{expected}</pre>" in details
        assert "<tr><th>b</th><td>x<br>y</td></tr>" in page
        assert "<tr><th>e</th><td>&quot;&quot;</td></tr>" in page
    assert build_decision_view(call).arguments == json.dumps(
        arguments, ensure_ascii=False, indent=2, sort_keys=True
    )


@pytest.mark.parametrize(
    ("justification", "evidence", "shown"),
    [("why-1f", "", True), ("why-1f", "proof-1f", False), ("", "proof-1f", False)],
    ids=["empty-evidence", "given", "empty-justification"],
)
def test_empty_evidence_says_the_agent_cites_none(
    call, decider, justification, evidence, shown
):
    set_text(call, "justification", justification)
    set_text(call, "evidence", evidence)
    page = client_of(decider).get(accept_url(call)).content.decode()
    assert ("L’agent ne cite aucune preuve." in page) is shown


def test_the_texts_of_the_agent_are_labelled_apart_from_the_message_of_the_requester(
    call, decider
):
    page = client_of(decider).get(accept_url(call)).content.decode()
    before, _, agent_part = page.partition("<h2>Texte de l’agent</h2>")
    assert "Message du demandeur, transmis par l’agent" in before
    assert "Message du demandeur" not in agent_part
    assert "<th>justification</th>" in agent_part
    assert "<th>preuves (citées par l’agent, non vérifiées)</th>" in agent_part


def test_the_breadcrumb_links_to_the_page_of_the_call(known, decider):
    for call in (arrive(known), arrive(known)):
        for url in (accept_url(call), refuse_url(call)):
            page = client_of(decider).get(url).content.decode()
            assert f'<li><a href="{change_url(call)}">{call}</a></li>' in page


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


def arrival(known, **changes):
    response = gate_client().post(
        reverse("reststroke:arrival"),
        {**BODY, "origin_reference": f"origin-{next(origins)}", **changes},
        content_type="application/json",
    )
    assert response.status_code == 201
    return Call.objects.get(pk=response.json()["call"])


def refuse_by_person(known, decider, **changes):
    refused = arrive(known, **changes)
    decide(
        refused,
        decider,
        Decision.Outcome.REFUSED,
        "reason-of-a-person",
        fingerprint=refused.fingerprint,
    )
    return refused, "reason-of-a-person"


def refuse_by_rule(known, decider, **changes):
    rule = Rule.objects.create(tool=Tool.objects.get(), effect=Rule.Effect.REFUSE)
    refused = arrival(known, **changes)
    rule.delete()
    return refused, "refused_by_rule"


def refuse_at_entry(known, decider, **changes):
    get_user_model().objects.filter(pk=known.pk).update(is_active=False)
    refused = arrival(known, **changes)
    get_user_model().objects.filter(pk=known.pk).update(is_active=True)
    return refused, "not_allowed"


REFUSALS = {
    "person": refuse_by_person,
    "rule": refuse_by_rule,
    "entry": refuse_at_entry,
}


def refusal_time(call):
    decision = call.decisions.last()
    return decision.decided_at if decision else last_entry(call).created_at


@pytest.mark.parametrize("kind", REFUSALS)
def test_a_new_call_shows_the_earlier_refusal_as_the_agent_got_it(kind, known, decider):
    refused, reason = REFUSALS[kind](known, decider)
    gate_answer = gate_client().get(reverse("reststroke:answer", args=[refused.pk]))
    assert gate_answer.json()["reason"] == reason

    page = client_of(decider).get(refuse_url(arrive(known))).content.decode()

    assert "Refus précédents de cet outil dans cette session" in page
    assert f"<td>{reason}</td>" in page
    moment = formats.date_format(
        timezone.localtime(refusal_time(refused)), "DATETIME_FORMAT"
    )
    assert f"<td>{moment}</td>" in page


def test_the_reason_of_a_person_shows_its_hidden_characters(known, decider):
    refused = arrive(known)
    decide(
        refused,
        decider,
        Decision.Outcome.REFUSED,
        "a\u202eb\x01c",
        fingerprint=refused.fingerprint,
    )

    page = client_of(decider).get(refuse_url(arrive(known))).content.decode()

    assert "<td>a\\u202eb\\u0001c</td>" in page
    assert not {"\u202e", "\x01"} & set(page)


def test_two_earlier_refusals_show_newest_first(known, decider):
    for reason in ("reason-first", "reason-second"):
        refused = arrive(known)
        decide(
            refused,
            decider,
            Decision.Outcome.REFUSED,
            reason,
            fingerprint=refused.fingerprint,
        )

    page = client_of(decider).get(refuse_url(arrive(known))).content.decode()

    assert page.index("reason-second") < page.index("reason-first")


def earlier_other_session(known, decider):
    return refuse_by_person(known, decider, session_reference="session-2")


def earlier_other_tool(known, decider):
    other = reviewed_tool(
        server="docs", name="other", sends_data_out=False, arguments=OPEN
    )
    DecisionRight.objects.create(tool=other, group=Group.objects.get())
    return refuse_by_person(known, decider, tool="other")


def earlier_expired(known, decider):
    expired = arrive(known)
    Call.objects.filter(pk=expired.pk).update(status=CallStatus.EXPIRED)


def earlier_accepted(known, decider):
    accepted = arrive(known)
    decide(
        accepted,
        decider,
        Decision.Outcome.ACCEPTED,
        fingerprint=accepted.fingerprint,
    )


@pytest.mark.parametrize(
    "earlier",
    [earlier_other_session, earlier_other_tool, earlier_expired, earlier_accepted],
)
def test_other_calls_are_not_earlier_refusals(earlier, known, decider):
    earlier(known, decider)

    page = client_of(decider).get(refuse_url(arrive(known))).content.decode()

    assert "Refus précédents" not in page
    assert "reason-of-a-person" not in page


def test_a_refusal_that_arrived_after_the_call_is_not_shown(known, decider):
    viewed = arrive(known)
    refuse_by_person(known, decider)

    page = client_of(decider).get(refuse_url(viewed)).content.decode()

    assert "Refus précédents" not in page


def test_two_calls_with_the_same_time_count_by_their_pk(known, decider):
    first, _ = refuse_by_person(known, decider)
    second, _ = refuse_by_person(known, decider)
    Call.objects.filter(pk=second.pk).update(created_at=first.created_at)
    second.refresh_from_db()

    assert len(build_decision_view(second).earlier_refusals) == 1
    assert build_decision_view(first).earlier_refusals == []


def test_the_view_makes_no_query_per_earlier_refusal(known, decider):
    refuse_by_person(known, decider)
    viewed = arrive(known)
    with CaptureQueriesContext(connection) as one:
        build_decision_view(viewed)
    for _ in range(3):
        refuse_by_person(known, decider)
    viewed = arrive(known)
    with CaptureQueriesContext(connection) as four:
        assert len(build_decision_view(viewed).earlier_refusals) == 4

    assert len(four) == len(one)


def set_mark(call, value):
    Tool.objects.filter(pk=call.tool_id).update(sends_data_out=value)


def remove_tool(call):
    Tool.objects.filter(pk=call.tool_id).delete()


@pytest.mark.parametrize(
    ("change", "shown"),
    [
        (lambda call: set_mark(call, True), True),
        (lambda call: None, False),
        (remove_tool, True),
    ],
    ids=["marked", "not-marked", "tool-removed"],
)
def test_the_view_reads_the_mark_of_the_tool_when_the_page_loads(call, change, shown):
    change(call)

    assert build_decision_view(Call.objects.get(pk=call.pk)).sends_data_out is shown


def test_the_view_shows_no_mark_when_it_is_removed_after_the_arrival(known, tool):
    Tool.objects.filter(pk=tool.pk).update(sends_data_out=True)
    marked_at_arrival = arrive(known)
    set_mark(marked_at_arrival, False)

    view = build_decision_view(Call.objects.get(pk=marked_at_arrival.pk))

    assert view.sends_data_out is False


def test_the_page_shows_the_mark_first_and_next_to_the_mark_above_the_rights(
    call, decider
):
    label = "Marqué « envoie des données à l’extérieur »"
    above = "Au-delà des droits du demandeur"
    client = client_of(decider)

    unmarked = client.get(refuse_url(call)).content.decode()
    set_mark(call, True)
    Call.objects.filter(pk=call.pk).update(rights_class=Call.RightsClass.ABOVE)
    marked = client.get(refuse_url(call)).content.decode()

    assert label not in unmarked
    assert label in marked
    assert (
        marked.index(label) < marked.index(above) < marked.index("reststroke-sections")
    )
