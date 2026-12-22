import pytest
from admin_decisions_helpers import accept_url, change_url, refuse_url
from inbox_calls import accepted_by
from tools import allow_decisions, client_of, staff

from reststroke.models import Call

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def english(settings):
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def other(tool):
    user = staff("other", ("view_call",))
    allow_decisions(user, tool)
    return user


@pytest.fixture
def call(call):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    call.refresh_from_db()
    return call


def test_the_admin_page_offers_the_refusal_only_to_the_person_who_accepted(
    call, decider, other
):
    accepted_by(call, decider)

    mine = client_of(decider).get(change_url(call)).content.decode()
    assert accept_url(call) not in mine
    assert refuse_url(call) in mine

    theirs = client_of(other).get(change_url(call)).content.decode()
    assert accept_url(call) in theirs
    assert refuse_url(call) in theirs

    response = client_of(decider).get(accept_url(call))
    assert response.status_code == 302
    assert response.url == change_url(call)


def test_the_admin_page_says_how_many_approvals_what_asks_for_them_and_who_accepted(
    call, decider, other
):
    accepted_by(call, decider)

    page = client_of(other).get(change_url(call)).content.decode()

    assert "Approvals: 1 of 2" in page
    assert "Number set by: the tool" in page
    assert "Accepted by: decider" in page


def test_the_admin_page_of_a_call_that_needs_one_approval_says_nothing_of_them(
    call, decider
):
    Call.objects.filter(pk=call.pk).update(approvals_needed=1)

    page = client_of(decider).get(change_url(call)).content.decode()

    assert "Approvals:" not in page
    assert "Number set by" not in page
