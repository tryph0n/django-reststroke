import re
from datetime import timedelta

import pytest
from agents import make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from test_inbox_decision import arrive, client_of, person, url
from tools import reviewed_tool

from reststroke.models import Call, CallRight, OwnCallRight
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db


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
    return person("decider", tool)


def listed(user):
    """Return the rows of the list that ``user`` gets."""
    response = client_of(user).get(reverse("reststroke_inbox:list"))
    assert response.status_code == 200
    return response.context["rows"]


def listed_pks(user):
    return [row.call.pk for row in listed(user)]


def test_a_person_sees_the_pending_calls_of_the_tools_they_may_decide(
    known, tool, decider
):
    reviewed_tool(server="docs", name="other", sends_data_out=False, arguments=OPEN)
    own = arrive(known)
    arrive(known, tool="other")

    assert listed_pks(decider) == [own.pk]
    assert listed_pks(person("viewer")) == []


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
    call = arrive(known)
    Call.objects.filter(pk=call.pk).update(rights_class=rights)

    assert (call.pk in listed_pks(known)) is shown
    page = client_of(known).get(url("decision", call))
    assert (page.status_code == 200) is shown


def test_the_mark_is_on_a_call_above_the_rights_of_its_requester(known, tool, decider):
    CallRight.objects.create(tool=tool, group=Group.objects.create(name="callers"))
    known.groups.set(Group.objects.filter(name="callers"))
    within = arrive(known)
    person("stranger")
    above = arrive(known, requester="stranger")
    assert Call.objects.get(pk=within.pk).rights_class == Call.RightsClass.WITHIN
    assert Call.objects.get(pk=above.pk).rights_class == Call.RightsClass.ABOVE

    marks = {row.call.pk: row.above_rights for row in listed(decider)}

    assert marks == {
        within.pk: "",
        above.pk: str(Call.RightsClass.ABOVE.label),
    }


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
    call = arrive(known)
    Call.objects.filter(pk=call.pk).update(status=status)

    assert listed_pks(decider) == []


@pytest.mark.parametrize("login", ["anonymous", "inactive"])
def test_a_person_who_is_not_logged_in_goes_to_the_login_page(known, decider, login):
    arrive(known)
    client = Client()
    if login == "inactive":
        client.force_login(decider)
        decider.is_active = False
        decider.save()

    response = client.get(reverse("reststroke_inbox:list"))

    assert response.status_code == 302
    assert response.url.startswith(reverse("admin:login"))


def test_each_row_links_to_its_call_and_the_oldest_call_comes_first(known, decider):
    newest = arrive(known)
    oldest = arrive(known)
    Call.objects.filter(pk=oldest.pk).update(
        created_at=newest.created_at - timedelta(hours=1)
    )

    rows = listed(decider)

    assert [(row.call.pk, row.url) for row in rows] == [
        (oldest.pk, url("decision", oldest)),
        (newest.pk, url("decision", newest)),
    ]


def test_a_tool_name_with_a_hidden_character_shows_in_the_visible_form(known):
    name = "se" + chr(0x202E) + "arch"
    hidden = reviewed_tool(
        server="docs", name=name, sends_data_out=False, arguments=OPEN
    )
    arrive(known, tool=name)
    user = person("hidden-decider", hidden)

    response = client_of(user).get(reverse("reststroke_inbox:list"))

    assert chr(0x202E) not in response.content.decode()
    assert "docs/se\\u202earch" in response.content.decode()


def test_the_number_of_queries_does_not_grow_with_the_number_of_calls(
    known, tool, decider
):
    def count():
        client = client_of(decider)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse("reststroke_inbox:list"))
        return len(queries)

    arrive(known)
    one = count()
    for _ in range(4):
        arrive(known)

    assert count() == one


def page_of(user, settings):
    settings.LANGUAGE_CODE = "en"
    response = client_of(user).get(reverse("reststroke_inbox:list"))
    return response.content.decode()


def test_each_row_shows_the_message_of_the_requester_in_its_visible_form(
    known, decider
):
    message = "first" + chr(0x202E) + "line\nsecond line"
    call = arrive(known)
    Call.objects.filter(pk=call.pk).update(requester_message=message)

    rows = listed(decider)
    page = client_of(decider).get(reverse("reststroke_inbox:list")).content.decode()

    assert rows[0].message == "first\\u202eline\nsecond line"
    assert chr(0x202E) not in page
    assert "first\\u202eline<br>second line" in page


def test_the_time_left_shows_under_the_deadline_of_a_call_that_has_one(
    known, decider, settings
):
    with_deadline = arrive(known)
    arrive(known)
    Call.objects.filter(pk=with_deadline.pk).update(
        deadline=timezone.now() + timedelta(hours=5, minutes=30)
    )
    Call.objects.exclude(pk=with_deadline.pk).update(deadline=None)

    page = page_of(decider, settings)

    assert page.count(" left") == 1
    assert "5\xa0hours" in page


@pytest.mark.parametrize(
    ("count", "summary"),
    [
        (0, "The pending calls that you may decide."),
        (1, "1 call waits for your decision · oldest first."),
        (3, "3 calls wait for your decision · oldest first."),
    ],
)
def test_the_summary_gives_the_number_of_calls_and_the_empty_state(
    known, decider, settings, count, summary
):
    for _ in range(count):
        arrive(known)

    page = page_of(decider, settings)

    assert summary in page
    assert ("No call waits for your decision." in page) is (count == 0)


def test_the_tab_shows_the_count_to_a_person_who_may_decide_and_not_to_another(
    known, decider, settings
):
    arrive(known)
    arrive(known)

    page = page_of(decider, settings)

    assert re.search(
        r'<a class="reststroke-tab" href="[^"]*" aria-current="page">'
        r"Calls to decide \(2\)</a>",
        page,
    )
    assert "reststroke-tab" not in page_of(person("viewer"), settings)
