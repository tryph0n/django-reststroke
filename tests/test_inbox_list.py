import re
from datetime import timedelta

import pytest
from declarations import OPEN
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone, translation
from django.utils.html import strip_tags
from inbox_calls import accepted_by
from inbox_helpers import arrive, url
from requesters import make_known
from tools import client_of, person, reviewed_tool, search_tool

from reststroke.models import Call, CallRight, OwnCallRight
from reststroke.pages.call_rows import listed_calls
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def listed(user):
    """Return the rows of the list that ``user`` gets."""
    response = client_of(user).get(reverse("reststroke_inbox:list"))
    assert response.status_code == 200
    return response.context["rows"]


def expires_in(call, hours):
    """Set the deadline of a call to this many hours from now, or to none."""
    deadline = None if hours is None else timezone.now() + timedelta(hours=hours)
    Call.objects.filter(pk=call.pk).update(deadline=deadline)


def listed_pks(user):
    return [row.call.pk for row in listed(user)]


def test_a_person_sees_the_pending_calls_of_the_tools_they_may_decide(
    known, tool, decider
):
    reviewed_tool(server="docs", name="other", sends_data_out=False, arguments=OPEN)
    own = arrive()
    arrive(tool="other")

    assert listed_pks(decider) == [own.pk]


@pytest.mark.parametrize(
    ("rights", "reserved", "shown"),
    [
        (Call.RightsClass.WITHIN, False, True),
        (Call.RightsClass.ABOVE, False, False),
        (Call.RightsClass.WITHIN, True, False),
    ],
    ids=["within-rights", "above-rights", "reserved-to-a-right"],
)
def test_a_person_sees_their_own_call_when_they_may_decide_it(
    known, tool, decider, rights, reserved, shown
):
    known.groups.set(decider.groups.all())
    if reserved:
        OwnCallRight.objects.create(tool=tool, group=Group.objects.create(name="own"))
    call = arrive()
    Call.objects.filter(pk=call.pk).update(rights_class=rights)

    assert (call.pk in listed_pks(known)) is shown
    page = client_of(known).get(url("decision", call)).content.decode()
    assert (url("accept", call) in page) is shown


def test_the_mark_is_on_a_call_above_the_rights_of_its_requester(known, tool, decider):
    CallRight.objects.create(tool=tool, group=Group.objects.create(name="callers"))
    known.groups.set(Group.objects.filter(name="callers"))
    within = arrive()
    person("stranger")
    above = arrive(requester="stranger")
    assert Call.objects.get(pk=within.pk).rights_class == Call.RightsClass.WITHIN
    assert Call.objects.get(pk=above.pk).rights_class == Call.RightsClass.ABOVE

    marks = {row.call.pk: row.marks for row in listed(decider)}

    assert marks == {within.pk: [], above.pk: [str(Call.RightsClass.ABOVE.label)]}


@pytest.mark.parametrize(
    ("needed", "given", "shown"),
    [(1, 0, ""), (2, 0, "0 of 2 approvals"), (3, 1, "1 of 3 approvals")],
    ids=["one-is-enough", "none-given", "one-given"],
)
def test_a_call_that_needs_several_approvals_is_flagged_with_those_it_has(
    tool, known, decider, needed, given, shown
):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(
        approvals_needed=needed, rights_class=Call.RightsClass.WITHIN
    )
    call.refresh_from_db()
    for number in range(given):
        accepted_by(call, person(f"approver-{number}", tool))

    with translation.override("en"):
        [row] = listed_calls([call], decider)

    assert row.approvals == shown
    assert row.flagged is bool(shown)


@pytest.mark.parametrize(
    "status",
    [
        CallStatus.ACCEPTED,
        CallStatus.FORWARDED,
        CallStatus.REFUSED,
        CallStatus.EXPIRED,
    ],
)
def test_a_call_that_is_not_pending_is_not_listed(known, decider, status):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(status=status)

    assert listed_pks(decider) == []


def test_each_row_links_to_its_call_and_the_first_to_expire_comes_first(known, decider):
    later, sooner = arrive(), arrive()
    expires_in(later, hours=9)
    expires_in(sooner, hours=2)

    rows = listed(decider)

    assert [(row.call.pk, row.url) for row in rows] == [
        (sooner.pk, url("decision", sooner)),
        (later.pk, url("decision", later)),
    ]


def test_a_tool_name_with_a_hidden_character_shows_in_the_visible_form(known):
    name = "se" + chr(0x202E) + "arch"
    hidden = reviewed_tool(
        server="docs", name=name, sends_data_out=False, arguments=OPEN
    )
    arrive(tool=name)
    user = person("hidden-decider", hidden)

    response = client_of(user).get(reverse("reststroke_inbox:list"))

    assert response.context["rows"][0].action == "docs/se\\u202earch"
    assert chr(0x202E) not in response.content.decode()


@pytest.mark.parametrize("approvals", [1, 3], ids=["one-approval", "several-approvals"])
def test_the_number_of_queries_does_not_grow_with_the_number_of_calls(
    known, tool, decider, approvals
):
    def count():
        client = client_of(decider)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse("reststroke_inbox:list"))
        return len(queries)

    def arrive_needing():
        Call.objects.filter(pk=arrive().pk).update(approvals_needed=approvals)

    arrive_needing()
    one = count()
    for _ in range(4):
        arrive_needing()

    assert count() == one


def page_of(user, settings):
    settings.LANGUAGE_CODE = "en"
    response = client_of(user).get(reverse("reststroke_inbox:list"))
    return response.content.decode()


def describe(tool, sentence="", main=""):
    """Give the tool a sentence and a main argument, as an administrator does."""
    tool.what_it_does, tool.main_argument = sentence, main
    tool.save()


@pytest.mark.parametrize(
    ("sentence", "main", "action", "value", "alone"),
    [
        ("Searches the docs.", "", "Searches the docs", None, False),
        ("", "q", "docs/search", ("q", "hello", ""), False),
        ("", "", "docs/search", None, True),
    ],
    ids=["sentence", "main-argument", "neither"],
)
def test_a_row_says_what_the_call_does_and_the_value_of_its_main_argument(
    tool, known, decider, settings, sentence, main, action, value, alone
):
    tool.arguments = {"q": {"type": "string"}}
    describe(tool, sentence, main)
    arrive(arguments={"q": "hello"})

    [row] = listed(decider)

    assert (row.action, row.value) == (action, value)
    neither = "Tool with no description and no main argument"
    assert (neither in page_of(decider, settings)) is alone


@pytest.mark.parametrize(
    ("declaration", "main", "shown"),
    [
        (
            {
                "to": {"type": "string", "target": True},
                "cc": {"type": "string", "target": True},
                "text": {"type": "string"},
            },
            "text",
            ("to", "bob"),
        ),
        (
            {
                "to": {"type": "string", "target": True},
                "cc": {"type": "string", "target": True, "required": False},
                "text": {"type": "string"},
            },
            "to",
            ("cc", "eve"),
        ),
        ({"to": {"type": "string"}, "text": {"type": "string"}}, "text", None),
        ({"to": {"type": "integer", "target": True}}, "", None),
    ],
    ids=["first target", "main argument is a target", "no target", "broken"],
)
def test_a_row_can_give_the_first_target_that_is_not_the_main_argument(
    known, tool, decider, declaration, main, shown
):
    call = arrive()
    call.tool.arguments, call.tool.main_argument = declaration, main
    call.arguments = {"text": "hello", "to": "bob", "cc": "eve"}

    [row] = listed_calls([call], decider)

    assert (row.target and (row.target.key, row.target.text)) == shown


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("", '""'),
        (4860.5, "4860.5"),
        (None, "null"),
        (["b", 1], '["b",1]'),
        ("a" + chr(0x202E) + "b", "a\\u202eb"),
    ],
    ids=["empty", "number", "null", "list", "hidden-character"],
)
def test_a_value_has_the_text_that_the_page_of_the_call_gives_to_it(
    tool, known, decider, value, shown
):
    describe(tool, main="q")
    call = arrive()
    Call.objects.filter(pk=call.pk).update(arguments={"q": value, "other": "secret"})

    [row] = listed(decider)
    view = client_of(decider).get(url("decision", call)).context["decision_view"]

    assert row.value == ("q", shown, "")
    assert view.argument_rows[0].text == shown


def test_the_list_shows_neither_the_request_nor_another_argument(
    tool, known, decider, settings
):
    describe(tool, main="q")
    call = arrive()
    Call.objects.filter(pk=call.pk).update(
        arguments={"q": "hello", "other": "not-main"}, requester_message="please help"
    )

    page = page_of(decider, settings)

    assert "hello" in page
    assert "not-main" not in page
    assert "please help" not in page


@pytest.mark.parametrize(
    ("hours", "shown", "soon"),
    [
        (5.5, "in 5\xa0hours, 29\xa0minutes", False),
        (0.5, "in 29\xa0minutes", True),
        (-0.5, "Deadline passed", True),
        (None, "", False),
    ],
    ids=["far", "within-the-hour", "passed", "no-deadline"],
)
def test_the_last_column_says_when_the_call_expires_and_marks_a_near_deadline(
    known, decider, settings, hours, shown, soon
):
    expires_in(arrive(), hours=hours)

    page = page_of(decider, settings)

    cell = re.search(r'cell-expires( reststroke-soon)?">([^<]*)<', page)
    assert cell.group(2).strip() == shown
    assert bool(cell.group(1)) is soon


@pytest.mark.parametrize(
    ("proof", "shown"),
    [("named", "named by assistant"), ("proven", "signed in, through assistant")],
)
def test_the_requester_column_says_how_the_requester_is_known(
    known, decider, settings, proof, shown
):
    call = arrive()
    Call.objects.filter(pk=call.pk).update(requester_proof=proof)

    assert shown in page_of(decider, settings)


def name_of_box(page, call):
    """Return the name that the elements of ``aria-labelledby`` give to a box."""
    ids = re.search(rf'value="{call.pk}" aria-labelledby="([^"]*)"', page)[1]
    texts = [
        re.search(rf'<(\w+)[^>]* id="{one}"[^>]*>(.*?)</\1>', page, re.DOTALL)[2]
        for one in ids.split()
    ]
    return " ".join(strip_tags(" ".join(texts)).split())


def test_the_box_of_each_call_says_its_action_its_main_value_and_its_number(
    known, tool, decider, settings
):
    describe(tool, sentence="Search the documents", main="query")
    calls = [arrive(arguments={"query": "solar"}) for _ in range(2)]

    page = page_of(decider, settings)

    assert [name_of_box(page, call) for call in calls] == [
        f"Tick to refuse Search the documents query solar Call {call.pk}"
        for call in calls
    ]


def test_no_link_or_form_of_the_list_accepts_a_call(known, decider, settings):
    call = arrive()

    page = page_of(decider, settings)

    assert url("decision", call) in page
    assert url("accept", call) not in page


def test_the_tab_shows_the_count_to_a_person_who_may_decide(known, decider, settings):
    arrive()
    arrive()

    page = page_of(decider, settings)

    assert re.search(
        r'<a class="reststroke-tab" href="[^"]*" aria-current="page">'
        r"To decide \(2\)</a>",
        page,
    )
