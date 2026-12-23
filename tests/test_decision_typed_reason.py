import pytest
from arrival_requests import change_arguments
from django.urls import reverse
from inbox_helpers import arrive, url
from requesters import make_known
from tools import allow_decisions, client_of, search_tool, staff

from reststroke.models import AuditEntry, Call, Decision
from reststroke.pages.decision_view import SHOW_NEW_CONTENT
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

REASON = "Not this tool.\nAsk the owner first."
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


def assert_the_new_content_with_the_reason(response, call):
    call.refresh_from_db()
    assert response.status_code == 200
    form = response.context["refusal_form"]
    assert form["reason"].value() == REASON
    assert not form.errors
    assert response.context["fingerprint"] == call.compute_fingerprint()
    assert NEW_ARGUMENTS in response.content.decode()


def assert_nothing_decided(call):
    call.refresh_from_db()
    assert call.status == CallStatus.PENDING
    assert not Decision.objects.exists()


@PAGES
def test_the_button_that_shows_the_new_content_keeps_the_reason_and_decides_nothing(
    call, reader, refuse_url_of
):
    client = client_of(reader)
    old = open_refusal_page(client, call, refuse_url_of)
    change_arguments(call)

    response = client.post(
        refuse_url_of(call),
        {"fingerprint": old, "reason": REASON, SHOW_NEW_CONTENT: "1"},
    )

    assert_the_new_content_with_the_reason(response, call)
    assert_nothing_decided(call)
    assert response.context["fingerprint"] != old


@PAGES
def test_a_refusal_that_comes_too_late_gives_the_new_content_with_the_reason(
    call, reader, refuse_url_of
):
    client = client_of(reader)
    old = open_refusal_page(client, call, refuse_url_of)
    change_arguments(call)

    response = client.post(refuse_url_of(call), {"fingerprint": old, "reason": REASON})

    assert_the_new_content_with_the_reason(response, call)
    assert "changed" in "".join(m.message for m in response.context["messages"])
    assert_nothing_decided(call)

    client.post(
        refuse_url_of(call),
        {"fingerprint": response.context["fingerprint"], "reason": REASON},
    )
    assert Decision.objects.get().reason == REASON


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

    assert "data-reststroke-reload" not in content
    assert f'<a href="{change_url}">Show the call as it is now</a>' in content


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
