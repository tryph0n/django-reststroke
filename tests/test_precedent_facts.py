"""The sentences on precedents: on the page of a call (inbox and admin) and in the list."""

import html

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation
from django.utils.html import strip_tags
from inbox_calls import accepted_by
from inbox_helpers import arrive
from requesters import make_known
from tools import allow_decisions, client_of, reviewed_tool, staff

pytestmark = pytest.mark.django_db

DECLARED = {
    "to": {"type": "any", "required": False},
    "invoice": {"type": "string", "required": False, "target": True},
}
NO_PRECEDENT = "none accepted before this call arrived had this value of to."
NOTHING_TO_COMPARE = "no call of this tool was accepted before this call arrived: to is compared with nothing."
NO_MAIN_ARGUMENT = (
    "No main argument is chosen for this tool: reststroke compares nothing."
)


def sees_each_record(user, value):
    return True


@pytest.fixture
def tool(settings):
    settings.RESTSTROKE_TARGET_VISIBILITY = {
        "docs/search": f"{__name__}.sees_each_record"
    }
    return reviewed_tool(
        server="docs",
        name="search",
        sends_data_out=True,
        arguments=DECLARED,
        main_argument="to",
    )


@pytest.fixture
def decider(tool):
    make_known(tool, call_right=False)
    user = staff("decider", ("view_call",))
    allow_decisions(user, tool)
    return user


def sent(**arguments):
    return arrive(arguments=arguments)


def pages(user, call):
    """Return the text of the inbox page and of the admin page of the call."""
    client = client_of(user)
    urls = (
        reverse("reststroke_inbox:decision", args=[call.pk]),
        reverse("admin:reststroke_call_change", args=[call.pk]),
    )
    return [
        " ".join(html.unescape(strip_tags(client.get(url).content.decode())).split())
        for url in urls
    ]


def test_a_value_that_no_accepted_call_had_says_so_on_both_pages(decider):
    other = sent(to="ann")
    accepted_by(other, decider)
    call = sent(to="bob")

    with translation.override("en"):
        texts = pages(decider, call)

    assert [NO_PRECEDENT in text for text in texts] == [True, True]
    assert [NOTHING_TO_COMPARE in text for text in texts] == [False, False]


def test_the_sentence_on_a_value_with_no_precedent_is_in_french(decider):
    accepted_by(sent(to="ann"), decider)
    call = sent(to="bob")

    with translation.override("fr"):
        texts = pages(decider, call)

    assert all(
        "aucun appel accepté avant l’arrivée de celui-ci n’avait cette valeur de to."
        in text
        for text in texts
    )


def test_a_tool_with_no_accepted_call_says_that_the_value_is_compared_with_nothing(
    decider,
):
    call = sent(to="bob")

    with translation.override("en"):
        texts = pages(decider, call)

    assert [NOTHING_TO_COMPARE in text for text in texts] == [True, True]
    assert [NO_PRECEDENT in text for text in texts] == [False, False]


def test_a_value_with_a_precedent_shows_no_sentence(decider):
    accepted_by(sent(to="ann"), decider)
    call = sent(to="ann")

    with translation.override("en"):
        texts = pages(decider, call)

    assert not any("Among the calls that you may decide" in text for text in texts)


def test_a_person_who_may_only_view_the_calls_reads_no_sentence(tool, decider):
    viewer = staff("viewer", ("view_call",))
    call = sent(to="bob", invoice="F-1")
    accepted_by(sent(to="ann", invoice="F-1"), decider)

    with translation.override("en"):
        texts = pages(viewer, call)

    assert not any(
        "Among the calls" in text or "Already accepted" in text for text in texts
    )


def test_a_marked_tool_with_no_main_argument_says_that_nothing_is_compared(
    tool, decider
):
    tool.main_argument = ""
    tool.save()
    call = sent(to="bob")

    with translation.override("en"):
        texts = pages(decider, call)

    assert [NO_MAIN_ARGUMENT in text for text in texts] == [True, True]


def test_a_tool_that_sends_no_data_out_says_nothing_of_a_missing_main_argument(
    tool, decider
):
    tool.main_argument = ""
    tool.sends_data_out = False
    tool.save()
    call = sent(to="bob")

    with translation.override("en"):
        texts = pages(decider, call)

    assert not any(NO_MAIN_ARGUMENT in text for text in texts)


def test_a_record_that_an_accepted_call_named_is_cited_with_a_link_to_that_call(
    decider,
):
    earlier = sent(to="ann", invoice="F-1")
    accepted_by(earlier, decider)
    call = sent(to="ann", invoice="F-1")
    client = client_of(decider)

    with translation.override("en"):
        texts = pages(decider, call)
        inbox_page = client.get(
            reverse("reststroke_inbox:decision", args=[call.pk])
        ).content.decode()
        admin_page = client.get(
            reverse("admin:reststroke_call_change", args=[call.pk])
        ).content.decode()

    assert all(
        f"Already accepted with this tool on F-1: call {earlier.pk}," in t
        for t in texts
    )
    assert (
        f'<a href="{reverse("reststroke_inbox:decision", args=[earlier.pk])}">{earlier.pk}</a>'
        in inbox_page
    )
    assert (
        f'<a href="{reverse("admin:reststroke_call_change", args=[earlier.pk])}">{earlier.pk}</a>'
        in admin_page
    )


def listed_texts(user):
    """Return the notes of each row of the list, by call number, as text."""
    response = client_of(user).get(reverse("reststroke_inbox:list"))
    return {
        row.call.pk: ["".join(part.text for part in note) for note in row.precedents]
        for row in response.context["rows"]
    }


def test_the_list_notes_a_value_with_no_precedent_and_a_record_already_accepted(
    decider,
):
    accepted_by(sent(to="ann", invoice="F-1"), decider)
    new_value = sent(to="bob")
    known_value = sent(to="ann")
    same_record = sent(to="ann", invoice="F-1")

    with translation.override("en"):
        texts = listed_texts(decider)

    assert texts == {
        new_value.pk: ["No visible precedent for to on arrival"],
        known_value.pk: [],
        same_record.pk: ["Already accepted on F-1"],
    }


def test_the_number_of_queries_of_the_list_page_does_not_grow_with_the_rows(decider):
    client = client_of(decider)
    url = reverse("reststroke_inbox:list")
    sent(to="ann", invoice="F-1")

    def queries():
        with CaptureQueriesContext(connection) as captured:
            assert client.get(url).status_code == 200
        return len(captured)

    one_row = queries()
    for number in range(5):
        sent(to=f"new-{number}", invoice="F-1")

    assert queries() == one_row
