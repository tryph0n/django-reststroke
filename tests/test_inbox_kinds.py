"""The calls to decide by kind of work, and the kind in the decision view (#449)."""

import re
from datetime import timedelta

import pytest
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from inbox_helpers import arrive
from requesters import make_known
from tools import client_of, person, reviewed_tool, search_tool

from reststroke.models import Call, KindOfWork

pytestmark = pytest.mark.django_db

RLO = chr(0x202E)


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def arrive_with(known, kind, age=0, **changes):
    """Arrive a call that has ``kind`` (a name or None), ``age`` minutes old."""
    call = arrive(known, **changes)
    Call.objects.filter(pk=call.pk).update(
        kind=KindOfWork.objects.get_or_create(name=kind)[0] if kind else None,
        created_at=call.created_at - timedelta(minutes=age),
    )
    return call


def groups_of(user):
    response = client_of(user).get(reverse("reststroke_inbox:list"))
    assert response.status_code == 200
    return [
        (group.name, [row.call.pk for row in group.rows])
        for group in response.context["groups"]
    ]


def test_the_list_groups_by_kind_with_no_kind_first_then_the_names_ignoring_case(
    known, decider
):
    pay_new = arrive_with(known, "pay", age=1)
    pay_old = arrive_with(known, "pay", age=9)
    fetch = arrive_with(known, "Fetch data")
    none_new = arrive_with(known, None, age=2)
    none_old = arrive_with(known, None, age=8)
    last = arrive_with(known, "Zoom")

    assert groups_of(decider) == [
        ("Sans type de travail", [none_old.pk, none_new.pk]),
        ("Fetch data", [fetch.pk]),
        ("pay", [pay_old.pk, pay_new.pk]),
        ("Zoom", [last.pk]),
    ]


def test_each_heading_gives_the_number_of_calls_of_its_group(known, decider, settings):
    settings.LANGUAGE_CODE = "en"
    arrive_with(known, "Pay")
    arrive_with(known, "Pay")
    arrive_with(known, "Fetch data")

    page = client_of(decider).get(reverse("reststroke_inbox:list")).content.decode()

    headings = re.findall(r"<h2[^>]*>(.*?)</h2>", page)
    assert headings == ["Fetch data · 1 call", "Pay · 2 calls"]


def test_a_kind_of_calls_that_the_person_may_not_decide_shows_no_group(known, decider):
    reviewed_tool(server="docs", name="pay", sends_data_out=False, arguments=OPEN)
    mine = arrive_with(known, "Fetch data")
    arrive_with(known, "Pay", tool="pay")
    arrive_with(known, "Fetch data", tool="pay")

    assert groups_of(decider) == [("Fetch data", [mine.pk])]


def test_the_list_has_no_group_no_kind_when_every_call_has_a_kind(
    known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    arrive_with(known, "Pay")

    page = client_of(decider).get(reverse("reststroke_inbox:list")).content.decode()

    assert "No kind" not in page


def test_the_number_of_queries_is_the_same_with_one_call_and_with_calls_of_several_kinds(
    known, decider
):
    def count():
        client = client_of(decider)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse("reststroke_inbox:list"))
        return len(queries)

    arrive_with(known, "Pay")
    one = count()
    for kind in ("Pay", "Fetch data", "Read", None, None, "Zoom"):
        arrive_with(known, kind)

    assert count() == one


@pytest.mark.parametrize("kind", [None, "Pay"])
@pytest.mark.parametrize(
    "page", ["reststroke_inbox:decision", "admin:reststroke_call_refuse"]
)
def test_the_decision_view_shows_the_kind_of_the_call_or_no_kind(
    known, settings, page, kind
):
    settings.LANGUAGE_CODE = "en"
    call = arrive_with(known, kind)
    reader = get_user_model().objects.create_superuser("reader")

    html = client_of(reader).get(reverse(page, args=[call.pk])).content.decode()

    assert re.search(rf"<th>kind of work</th>\s*<td>{kind or 'No kind'}</td>", html)


@pytest.mark.parametrize(
    "page", ["reststroke_inbox:decision", "admin:reststroke_call_refuse"]
)
def test_a_kind_name_with_a_format_character_shows_as_a_visible_escape_on_each_page(
    known, decider, page
):
    call = arrive_with(known, "Pa" + RLO + "y")
    reader = get_user_model().objects.create_superuser("reader")

    html = client_of(reader).get(reverse(page, args=[call.pk])).content.decode()
    listing = client_of(decider).get(reverse("reststroke_inbox:list")).content.decode()

    assert "Pa\\u202ey" in html
    assert "Pa\\u202ey" in listing
    assert RLO not in html
    assert RLO not in listing


def test_a_french_request_shows_the_new_texts_in_french(known, decider):
    call = arrive_with(known, "Pay")
    arrive_with(known, None)
    client = client_of(decider)

    listing = client.get(reverse("reststroke_inbox:list")).content.decode()
    detail = client.get(
        reverse("reststroke_inbox:decision", args=[call.pk])
    ).content.decode()

    assert "par type de travail" in listing
    assert "Sans type de travail · 1 appel" in listing
    assert "<th>type de travail</th>" in detail
