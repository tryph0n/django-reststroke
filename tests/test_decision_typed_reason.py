import pytest
from arrival_requests import change_arguments
from django.contrib.messages import get_messages
from django.urls import reverse
from inbox_helpers import arrive, url
from requesters import make_known
from tools import allow_decisions, client_of, person, search_tool, staff

from reststroke.calls.decisions import decide
from reststroke.models import AuditEntry, Call, Decision
from reststroke.pages.decision_view import SHOW_NEW_CONTENT
from reststroke.rights import NO_RIGHT_TO_DECIDE
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

DETAILS = "Not this tool. Ask the owner first."
POSTED = {"wrong": "query", "details": DETAILS}
NEW_ARGUMENTS = "changed-7f3a"


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def reader():
    tool = search_tool()
    user = staff("reader", ("view_call",))
    allow_decisions(user, tool)
    make_known(tool, call_right=False)
    return user


@pytest.fixture
def call(reader):
    return arrive()


def inbox_refuse(call):
    return url("refuse", call)


def admin_refuse(call):
    return reverse("admin:reststroke_call_refuse", args=[call.pk])


PAGES = pytest.mark.parametrize(
    "refuse_url_of", [inbox_refuse, admin_refuse], ids=["inbox", "admin"]
)


def open_refusal_page(client, call, refuse_url_of):
    """Load the page that refuses, as it is before the content changes."""
    page = client.get(
        url("decision", call) if refuse_url_of is inbox_refuse else refuse_url_of(call)
    )
    return page.context["fingerprint"]


def assert_the_new_content_with_the_text(response, call, *, choice):
    call.refresh_from_db()
    assert response.status_code == 200
    form = response.context["refusal_form"]
    assert form["details"].value() == DETAILS
    assert not form.errors
    page = response.content.decode()
    assert ("Your choice: <code>query</code> is wrong. Nothing is sent." in page) is (
        choice
    )
    assert response.context["fingerprint"] == call.compute_fingerprint()
    assert NEW_ARGUMENTS in page


def assert_nothing_decided(call):
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()


@PAGES
def test_the_button_that_shows_the_new_content_keeps_the_text_and_decides_nothing(
    call, reader, refuse_url_of
):
    client = client_of(reader)
    old = open_refusal_page(client, call, refuse_url_of)
    change_arguments(call)

    response = client.post(
        refuse_url_of(call),
        {"fingerprint": old, "details": DETAILS, SHOW_NEW_CONTENT: "1"},
    )

    assert_the_new_content_with_the_text(response, call, choice=False)
    assert_nothing_decided(call)
    assert response.context["fingerprint"] != old


@PAGES
def test_a_refusal_that_comes_too_late_gives_the_new_content_with_the_choice(
    call, reader, refuse_url_of
):
    client = client_of(reader)
    old = open_refusal_page(client, call, refuse_url_of)
    change_arguments(call)

    response = client.post(refuse_url_of(call), {"fingerprint": old, **POSTED})

    assert_the_new_content_with_the_text(response, call, choice=True)
    assert "changed" in "".join(m.message for m in response.context["messages"])
    assert_nothing_decided(call)

    client.post(
        refuse_url_of(call),
        {"fingerprint": response.context["fingerprint"], **POSTED},
    )
    assert Decision.objects.get().reason == f"query: {DETAILS}"


def errors_of(response):
    """Return the page and its messages, which are all errors."""
    page = response.content.decode()
    assert "<title>Error: " in page
    return page, [m.message for m in response.context["messages"]]


@PAGES
@pytest.mark.parametrize(
    ("posted", "message", "place"),
    [
        (
            {"wrong": "nope", "details": DETAILS},
            "Nothing is sent: choose a reason to refuse.",
            "reststroke-why_error",
        ),
        (
            {"reason": "other"},
            "Nothing is sent: this reason needs details.",
            "id_details",
        ),
    ],
    ids=["unknown-argument", "no-details"],
)
def test_a_refusal_with_an_error_gives_the_page_back_and_leaves_no_trace(
    call, reader, refuse_url_of, posted, message, place
):
    entries = AuditEntry.objects.count()

    response = client_of(reader).post(
        refuse_url_of(call), {"fingerprint": call.compute_fingerprint(), **posted}
    )

    page, errors = errors_of(response)
    assert response.status_code == 200
    assert errors == [f'{message} <a href="#{place}">Correct it</a>']
    assert f'id="{place}"' in page
    details = response.context["refusal_form"]["details"].value()
    assert details == posted.get("details")
    assert_nothing_decided(call)
    assert AuditEntry.objects.count() == entries


def content_changed(call, other):
    change_arguments(call)


def accepted_by_another(call, other):
    decide(
        call, other, Decision.Outcome.ACCEPTED, fingerprint=call.compute_fingerprint()
    )


@PAGES
@pytest.mark.parametrize(
    ("moved", "message"),
    [
        (
            content_changed,
            "Nothing is sent: the content changed. Read the call again.",
        ),
        (
            accepted_by_another,
            (
                "Your decision is not recorded: this call does not wait for a "
                "decision any more."
            ),
        ),
    ],
)
def test_a_refusal_with_no_reason_of_a_call_that_moved_says_only_that_it_moved(
    call, reader, refuse_url_of, moved, message
):
    other = person("other", call.tool)
    fingerprint = call.compute_fingerprint()
    moved(call, other)

    response = client_of(reader).post(
        refuse_url_of(call), {"fingerprint": fingerprint}, follow=True
    )

    page, errors = errors_of(response)
    assert errors == [message]
    assert "Choose a reason to refuse." not in page
    assert not Decision.objects.filter(decided_by=reader).exists()


@PAGES
def test_a_person_who_may_not_decide_cannot_find_out_the_arguments_of_a_call(
    call, reader, refuse_url_of
):
    reader.groups.clear()

    def answer_to(argument):
        response = client_of(reader).post(
            refuse_url_of(call),
            {
                "fingerprint": call.compute_fingerprint(),
                "wrong": argument,
                "details": DETAILS,
            },
        )
        entry = AuditEntry.objects.filter(call=call).last()
        assert entry.reason_code == NO_RIGHT_TO_DECIDE
        told = [str(message) for message in get_messages(response.wsgi_request)]
        return response.status_code, response.get("Location"), told, response.content

    assert answer_to("query") == answer_to("nope")
    assert_nothing_decided(call)


@PAGES
def test_a_person_who_already_accepted_refuses_with_the_same_reasons(
    call, reader, refuse_url_of
):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    accepted_by_another(call, reader)
    client = client_of(reader)

    fingerprint = open_refusal_page(client, call, refuse_url_of)
    client.post(refuse_url_of(call), {"fingerprint": fingerprint, **POSTED})

    refusal = Decision.objects.get(outcome=Decision.Outcome.REFUSED)
    assert (refusal.decided_by, refusal.reason_code) == (reader, "wrong_value")


@pytest.mark.parametrize(
    "page", [lambda call: url("decision", call), admin_refuse], ids=["inbox", "admin"]
)
def test_the_button_is_in_the_form_that_refuses(call, reader, page):
    content = client_of(reader).get(page(call)).content.decode()

    assert 'id="reststroke-refuse-form"' in content
    assert f'form="reststroke-refuse-form" name="{SHOW_NEW_CONTENT}"' in content


def test_the_accept_page_keeps_its_link_to_the_call(call, reader):
    accept = reverse("admin:reststroke_call_accept", args=[call.pk])
    change_url = reverse("admin:reststroke_call_change", args=[call.pk])

    content = client_of(reader).get(accept).content.decode()

    assert SHOW_NEW_CONTENT not in content
    assert f'href="{change_url}">See the call as it is now</a>' in content


def test_a_person_without_the_right_gets_not_found_and_no_audit_entry(call, reader):
    client = client_of(reader)
    old = client.get(url("decision", call)).context["fingerprint"]
    reader.groups.clear()
    entries = AuditEntry.objects.count()

    response = client.post(
        inbox_refuse(call), {"fingerprint": old, SHOW_NEW_CONTENT: "1"}
    )

    assert response.status_code == 404
    assert AuditEntry.objects.count() == entries


def test_the_status_says_the_content_changed_and_goes_back_when_it_is_the_same(
    call, reader
):
    client = client_of(reader)
    state_url = client.get(url("decision", call)).context["state_url"]
    original = Call.objects.get(pk=call.pk).arguments
    before = client.get(state_url).json()

    change_arguments(call)
    changed = client.get(state_url).json()
    change_arguments(call, original)

    assert changed["content_changed"] is True
    assert changed["label"] != before["label"]
    assert client.get(state_url).json() == before
