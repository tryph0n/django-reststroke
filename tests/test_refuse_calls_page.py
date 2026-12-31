"""The page that refuses several calls, and the result that the list shows after it."""

import re
from urllib.parse import urlencode

import pytest
from arrival_requests import change_arguments
from django.contrib.messages import get_messages
from django.db import connection, connections
from django.urls import reverse
from django.utils import translation
from inbox_calls import accepted_by
from inbox_helpers import arrive
from requesters import make_known
from sign_in_checks import IDP, LOCAL, MISSING, signed_in_client, the_page
from tools import client_of, person, reviewed_tool, search_tool

from reststroke.calls import group_refusal
from reststroke.calls.decisions import decide
from reststroke.calls.group_refusal import GroupResult
from reststroke.models import Agent, AgentToolRight, AuditEntry, Call, Decision
from reststroke.pages.refuse_calls import result_message
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

PAGE = reverse("reststroke_inbox:refuse_calls")
LIST = reverse("reststroke_inbox:list")
HIDDEN = re.compile(
    r'<input type="hidden" name="((?:call|fingerprint_)\d*)" value="(\w*)"'
)


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


@pytest.fixture
def client(known, decider):
    return client_of(decider)


@pytest.fixture
def forbidden(client):
    """A call that waits and that the person may not decide."""
    tool = reviewed_tool(server="docs", name="write", arguments={})
    AgentToolRight.objects.create(agent=Agent.objects.get(), tool=tool)
    return arrive(tool="write", arguments={})


@pytest.fixture
def call_1234(client, settings):
    """The call 1234, on a host that writes this number as "1,234" in a text."""
    settings.USE_THOUSAND_SEPARATOR = True
    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE reststroke_call ALTER id RESTART WITH 1234")
    return arrive()


def ticked(client, *numbers, **query):
    """Open the page with these calls ticked in the list."""
    return client.get(PAGE, {"call": numbers, **query})


def sent_by(response):
    """Return what the form of the page sends for its calls."""
    fields = {}
    for name, value in HIDDEN.findall(response.content.decode()):
        fields.setdefault(name, []).append(value)
    return fields


def said(response):
    """Return the messages that the response leaves for the next page."""
    return [str(message) for message in get_messages(response.wsgi_request)]


def statuses(*calls):
    found = Call.objects.in_bulk([call.pk for call in calls])
    return [found[call.pk].status for call in calls]


def test_the_page_refuses_nothing_and_one_click_on_a_reason_refuses_each_call(client):
    calls = [arrive(), arrive()]

    page = ticked(client, *(call.pk for call in calls))

    assert "Refuse these 2 calls?" in page.content.decode()
    assert statuses(*calls) == [CallStatus.PENDING] * 2

    response = client.post(
        PAGE, {**sent_by(page), "reason": "other", "details": "Not this week"}
    )

    assert said(response) == ["2 of 2 calls refused."]
    decisions = Decision.objects.values_list("outcome", "reason_code", "reason")
    assert list(decisions) == [(Decision.Outcome.REFUSED, "other", "Not this week")] * 2


def test_the_boxes_of_the_list_open_the_page_with_their_calls_kind_and_sort(
    client, call_1234
):
    kept = "sort=requester&order=desc&kind=none"
    form = client.get(f"{LIST}?{kept}").content.decode().partition("<form class=")[2]
    fields = re.findall(r'<input[^>]* name="(\w+)" value="(\w+)"', form)
    action = re.search(r'action="([^"]*)"', form)[1]

    page = client.get(f"{action}?{urlencode(fields)}")
    response = client.post(
        page.context["refuse_url"], {**sent_by(page), "reason": "against_policy"}
    )

    assert response.url == f"{LIST}?{kept}"
    assert said(response) == ["1 of 1 call refused."]
    assert statuses(call_1234) == [CallStatus.REFUSED]


def test_the_name_of_a_box_points_to_plain_numbers(client, call_1234):
    page = client.get(LIST).content.decode()

    assert 'aria-labelledby="tick-title action-1234 call-1234"' in page
    ids = re.findall(r' id="((?:action|call)-[^"]*)"', page)
    assert sorted(ids) == ["action-1234", "call-1234"]


def test_with_no_call_ticked_the_list_comes_back_and_says_so(client):
    call = arrive()

    response = client.get(PAGE, follow=True)

    assert response.redirect_chain == [(LIST, 302)]
    assert "No call is ticked: tick the calls to refuse." in response.content.decode()
    assert statuses(call) == [CallStatus.PENDING]


def test_the_list_keeps_the_kind_and_the_sort_and_says_the_result_once(client):
    call = arrive()
    page = ticked(client, call.pk, kind="none", sort="requester", order="desc")
    action = page.context["refuse_url"]

    response = client.post(
        action, {**sent_by(page), "reason": "against_policy"}, follow=True
    )

    [(target, _)] = response.redirect_chain
    assert target == f"{LIST}?sort=requester&order=desc&kind=none"
    assert "1 of 1 call refused." in response.content.decode()
    assert "All done." in response.content.decode()
    assert "1 of 1 call refused." not in client.get(target).content.decode()


def test_a_call_that_the_person_may_not_decide_gives_what_a_missing_one_gives(
    forbidden, decider
):
    own = arrive()

    def page_and_result(number):
        client = client_of(decider)
        page = ticked(client, own.pk, number)
        sent = {
            "call": [number],
            f"fingerprint_{number}": forbidden.compute_fingerprint(),
            "reason": "against_policy",
        }
        return the_page(page), said(client.post(PAGE, sent))

    assert page_and_result(forbidden.pk) == page_and_result(MISSING)
    assert statuses(own, forbidden) == [CallStatus.PENDING] * 2


def test_the_fields_of_an_acceptance_accept_no_call_through_this_address(client):
    call = arrive()
    fingerprint = call.compute_fingerprint()

    client.post(
        PAGE,
        {
            "call": call.pk,
            f"fingerprint_{call.pk}": fingerprint,
            "fingerprint": fingerprint,
            "outcome": Decision.Outcome.ACCEPTED,
            "reason": "accepted",
            "personal_rule": "on",
        },
    )

    assert statuses(call) == [CallStatus.PENDING]
    assert not Decision.objects.exists()


@pytest.mark.parametrize(
    ("written", "line"),
    [
        ({"details": "my text"}, "Nothing is sent: choose a reason to refuse."),
        (
            {"reason": "unknown", "details": "my text"},
            "Nothing is sent: choose a reason to refuse.",
        ),
        (
            {"reason": "wrong_value", "details": " "},
            "Nothing is sent: this reason needs details.",
        ),
    ],
    ids=["Enter in the details", "unknown reason", "no details"],
)
def test_a_refusal_with_an_error_comes_back_with_the_same_calls_and_refuses_none(
    client, written, line
):
    calls = [arrive(), arrive()]
    sent = sent_by(ticked(client, *(call.pk for call in calls)))

    page = client.post(PAGE, {**sent, **written})

    assert page.status_code == 200
    assert sent_by(page) == sent
    html = page.content.decode()
    assert line in html
    assert f'name="details" value="{written["details"]}"' in html
    assert "Refuse these 2 calls?" in html
    assert statuses(*calls) == [CallStatus.PENDING] * 2


def test_a_call_that_changed_before_an_error_is_not_refused_by_the_next_click(client):
    changed, other = arrive(), arrive()
    sent = sent_by(ticked(client, changed.pk, other.pk))
    change_arguments(changed)
    page = client.post(PAGE, sent)

    response = client.post(PAGE, {**sent_by(page), "reason": "against_policy"})

    link = f'<a href="/inbox/calls/{changed.pk}/">{changed.pk}</a>'
    assert said(response) == [
        (
            "1 of 2 calls refused. "
            f"1 changed while you were reading and still waits: {link}."
        )
    ]
    assert statuses(changed, other) == [CallStatus.PENDING, CallStatus.REFUSED]


def test_a_call_left_out_after_an_error_is_not_refused_by_the_next_click(
    client, forbidden
):
    own = arrive()

    # No reason, and no fingerprint for either call.
    page = client.post(PAGE, {"call": [own.pk, forbidden.pk]})

    assert "1 ticked call cannot be refused" in page.content.decode()
    assert sent_by(page) == {"call": [str(own.pk)], f"fingerprint_{own.pk}": [""]}


def test_a_form_sent_twice_refuses_each_call_once(client):
    page = ticked(client, *(arrive().pk for _ in range(3)))
    sent = {**sent_by(page), "reason": "not_requested"}
    client.post(PAGE, sent, follow=True)

    response = client.post(PAGE, sent)

    assert said(response) == ["3 of 3 calls refused."]
    assert Decision.objects.count() == 3


def test_another_reason_other_details_or_another_person_is_no_second_click(
    client, tool
):
    other_reason, other_details, other_person = arrive(), arrive(), arrive()
    calls = [other_reason, other_details, other_person]
    sent = sent_by(ticked(client, *(call.pk for call in calls)))
    colleague = client_of(person("colleague", tool))
    first = {**sent, "reason": "other"}
    client.post(
        PAGE,
        {
            **first,
            "call": other_reason.pk,
            "reason": "against_policy",
            "details": "Third",
        },
        follow=True,
    )
    client.post(
        PAGE,
        {**first, "call": other_details.pk, "details": "First"},
        follow=True,
    )
    colleague.post(PAGE, {**first, "call": other_person.pk, "details": "Third"})

    response = client.post(PAGE, {**first, "details": "Third"})

    assert said(response) == ["0 of 3 calls refused. 3 were no longer waiting."]
    assert Decision.objects.count() == 3


@pytest.mark.parametrize("atomic", [False, True], ids=["", "ATOMIC_REQUESTS"])
def test_an_error_on_the_third_call_keeps_the_first_two_refusals(
    client, monkeypatch, atomic
):
    monkeypatch.setitem(connections.settings["default"], "ATOMIC_REQUESTS", atomic)
    calls = [arrive() for _ in range(4)]
    page = ticked(client, *(call.pk for call in calls))

    def decide_but_not_the_third(call, *args, **kwargs):
        if call.pk == calls[2].pk:
            raise RuntimeError("the database is gone")
        return decide(call, *args, **kwargs)

    monkeypatch.setattr(group_refusal, "decide", decide_but_not_the_third)
    client.raise_request_exception = False

    response = client.post(PAGE, {**sent_by(page), "reason": "not_requested"})

    assert response.status_code == 500
    assert statuses(*calls) == [CallStatus.REFUSED] * 2 + [CallStatus.PENDING] * 2


def test_a_barred_sign_in_refuses_no_call_and_each_attempt_stays_in_the_audit(
    client, decider, settings, monkeypatch
):
    monkeypatch.setitem(connections.settings["default"], "ATOMIC_REQUESTS", True)
    calls = [arrive(), arrive()]
    sent = {**sent_by(ticked(client, *(c.pk for c in calls))), "reason": "other"}
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    barred = signed_in_client(settings, decider, LOCAL)

    response = barred.post(PAGE, {**sent, "details": "No"})

    assert response.status_code == 403
    assert statuses(*calls) == [CallStatus.PENDING] * 2
    attempts = AuditEntry.objects.filter(reason_code=SIGN_IN_WAY_NOT_ALLOWED)
    assert set(attempts.values_list("call", "person")) == {
        (call.pk, decider.pk) for call in calls
    }


def test_over_the_limit_nothing_is_refused_and_the_list_says_why(client):
    call = arrive()
    sent = {f"fingerprint_{call.pk}": call.compute_fingerprint(), "reason": "other"}
    missing = range(MISSING, MISSING + 99)

    within = client.post(PAGE, {**sent, "call": [call.pk, *missing], "details": "x"})
    waiting = arrive()
    sent[f"fingerprint_{waiting.pk}"] = waiting.compute_fingerprint()
    over = client.post(
        PAGE, {**sent, "call": [waiting.pk, call.pk, *missing], "details": "x"}
    )

    assert said(within)[0].startswith("1 of 100 calls refused.")
    assert over.url == LIST
    assert statuses(call, waiting) == [CallStatus.REFUSED, CallStatus.PENDING]
    assert "Nothing is refused: at most 100 calls at a time. Tick fewer calls." in said(
        over
    )


def test_a_call_that_the_person_already_accepted_can_still_be_refused(client, decider):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    call.refresh_from_db()
    accepted_by(call, decider)

    assert list(ticked(client, call.pk).context["fingerprints"]) == [call.pk]


def group_result(refused=0, closed=0, changed=0, withheld=0):
    """Return a result with this number of calls for each outcome."""
    return GroupResult(
        *(list(range(1, n + 1)) for n in (refused, closed, changed, withheld))
    )


@pytest.mark.parametrize(
    ("counts", "english_text", "french_text"),
    [
        (
            {"refused": 1},
            "1 of 1 call refused.",
            "1 appel sur 1 refusé.",
        ),
        (
            {"closed": 1},
            "0 of 1 call refused. 1 was no longer waiting.",
            "0 appel sur 1 refusé. 1 n’attendait déjà plus.",
        ),
        (
            {"refused": 1, "changed": 1, "withheld": 1},
            (
                "1 of 3 calls refused. 1 changed while you were reading and still waits: "
                "[1]. 1 was not refused: it does not exist, or you may not decide it."
            ),
            (
                "1 appel sur 3 refusé. 1 a changé pendant votre lecture et attend encore : "
                "[1]. 1 n’a pas été refusé : il n’existe pas, ou vous ne pouvez pas le "
                "décider."
            ),
        ),
        (
            {"refused": 2, "closed": 2, "changed": 2, "withheld": 2},
            (
                "2 of 8 calls refused. 2 were no longer waiting. 2 changed while you were "
                "reading and still wait: [1], [2]. 2 were not refused: they do not exist, "
                "or you may not decide them."
            ),
            (
                "2 appels sur 8 refusés. 2 n’attendaient déjà plus. 2 ont changé pendant "
                "votre lecture et attendent encore : [1], [2]. 2 n’ont pas été refusés : "
                "ils n’existent pas, ou vous ne pouvez pas les décider."
            ),
        ),
    ],
    ids=["one of one", "none of one", "one of each", "several of each"],
)
def test_the_result_counts_each_outcome_in_its_own_sentence(
    counts, english_text, french_text
):
    result = group_result(**counts)

    def text(language):
        with translation.override(language):
            message = result_message(result, "none")
        links = re.sub(
            r'<a href="/inbox/calls/(\d+)/\?kind=none">\1</a>', r"[\1]", message
        )
        return links.replace("\u00a0", " ")

    assert text("en") == english_text
    assert text("fr") == french_text


def test_a_form_sent_twice_leaves_one_result_sentence(client):
    page = ticked(client, *(arrive().pk for _ in range(2)))
    sent = {**sent_by(page), "reason": "not_requested"}
    client.post(PAGE, sent)

    response = client.post(PAGE, sent)

    assert said(response) == ["2 of 2 calls refused."]


def test_two_forms_with_other_results_leave_both_sentences(client):
    def form(*calls):
        fingerprints = {f"fingerprint_{c.pk}": c.compute_fingerprint() for c in calls}
        return {
            "call": [c.pk for c in calls],
            "reason": "not_requested",
            **fingerprints,
        }

    one, two = arrive(), [arrive(), arrive()]
    client.post(PAGE, form(one))

    response = client.post(PAGE, form(*two))

    assert said(response) == ["1 of 1 call refused.", "2 of 2 calls refused."]
