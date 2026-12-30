"""The calls to decide in one table with their kind, and the kind in the decision view."""

import re
from datetime import timedelta

import pytest
from declarations import OPEN
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from inbox_helpers import arrive
from requesters import make_known
from tools import client_of, person, reviewed_tool, search_tool, superuser

from reststroke.models import Call, KindOfWork

pytestmark = pytest.mark.django_db

RLO = chr(0x202E)
LIST = reverse("reststroke_inbox:list")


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
    call = arrive(**changes)
    Call.objects.filter(pk=call.pk).update(
        kind=KindOfWork.objects.get_or_create(name=kind)[0] if kind else None,
        created_at=call.created_at - timedelta(minutes=age),
    )
    return call


def page_of(user, query=""):
    response = client_of(user).get(LIST + query)
    assert response.status_code == 200
    return response


def order_of(user, query=""):
    return [row.call.pk for row in page_of(user, query).context["rows"]]


def test_the_list_is_one_table_with_the_kind_of_each_call_and_no_heading(
    known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    pay = arrive_with(known, "Pay", age=1)
    none = arrive_with(known, None, age=2)
    fetch = arrive_with(known, "Fetch data", age=3)

    page = page_of(decider).content.decode()

    assert "<h2" not in page
    assert page.count("<table") == 1
    assert "3 calls wait for your decision." in page
    kinds = [(row.call.pk, row.kind) for row in page_of(decider).context["rows"]]
    assert kinds == [
        (fetch.pk, "Fetch data"),
        (none.pk, "No kind"),
        (pay.pk, "Pay"),
    ]


def test_a_kind_of_calls_that_the_person_may_not_decide_shows_no_row(known, decider):
    reviewed_tool(server="docs", name="pay", sends_data_out=False, arguments=OPEN)
    mine = arrive_with(known, "Fetch data")
    arrive_with(known, "Pay", tool="pay")

    assert order_of(decider) == [mine.pk]


def test_the_kind_sort_puts_the_calls_of_one_kind_together_with_no_kind_first(
    known, decider
):
    pay_new = arrive_with(known, "pay", age=1)
    pay_old = arrive_with(known, "pay", age=9)
    fetch = arrive_with(known, "Fetch data")
    none = arrive_with(known, None, age=2)
    last = arrive_with(known, "Zoom")

    assert order_of(decider, "?sort=kind") == [
        none.pk,
        fetch.pk,
        pay_old.pk,
        pay_new.pk,
        last.pk,
    ]
    assert order_of(decider, "?sort=kind&order=desc") == [
        none.pk,
        last.pk,
        pay_old.pk,
        pay_new.pk,
        fetch.pk,
    ]


def test_an_unknown_sort_gives_the_page_in_the_default_order(known, decider):
    first = arrive_with(known, "Pay", age=5)
    second = arrive_with(known, "Pay", age=1)

    assert order_of(decider, "?sort=nothing&order=desc") == [first.pk, second.pk]


def test_a_repeated_sort_takes_the_last_value(known, decider):
    pay = arrive_with(known, "Pay", age=5)
    fetch = arrive_with(known, "Fetch data", age=1)

    assert order_of(decider, "?sort=arrived&sort=kind") == [fetch.pk, pay.pk]


@pytest.mark.parametrize(
    ("query", "sorted_label", "direction"),
    [
        ("", "arrived at", "ascending"),
        ("?sort=arrived&order=desc", "arrived at", "descending"),
        ("?sort=agent", "agent", "ascending"),
    ],
)
def test_only_the_sorted_header_has_aria_sort_also_on_the_default_page(
    known, decider, settings, query, sorted_label, direction
):
    settings.LANGUAGE_CODE = "en"
    arrive_with(known, "Pay")

    page = page_of(decider, query).content.decode()

    marked = re.findall(r'<th scope="col" aria-sort="(\w+)"><a[^>]*>([^<]*)<', page)
    assert marked == [(direction, sorted_label)]
    assert "aria-sort" not in page.replace(f'aria-sort="{direction}"', "", 1)


def test_the_arrow_is_hidden_from_a_screen_reader_and_not_in_the_link_name(
    known, decider
):
    arrive_with(known, "Pay")

    page = page_of(decider).content.decode()

    assert '<span class="reststroke-sort-arrow" aria-hidden="true">' in page


@pytest.mark.parametrize(
    "query",
    [
        "",
        "?sort=number",
        "?sort=tool&order=desc",
        "?sort=kind",
        "?sort=agent",
        "?sort=requester",
        "?sort=deadline&order=desc",
    ],
)
def test_the_number_of_queries_is_the_same_with_one_call_and_with_calls_of_several_kinds(
    known, decider, query
):
    def count():
        client = client_of(decider)
        with CaptureQueriesContext(connection) as queries:
            client.get(LIST + query)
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
    reader = superuser("reader")

    html = client_of(reader).get(reverse(page, args=[call.pk])).content.decode()

    cell = "dd" if page == "reststroke_inbox:decision" else "td"
    label = "dt" if page == "reststroke_inbox:decision" else "th"
    assert re.search(
        rf"<{label}>kind of work</{label}>\s*<{cell}>{kind or 'No kind'}</{cell}>", html
    )


@pytest.mark.parametrize(
    "page", ["reststroke_inbox:decision", "admin:reststroke_call_refuse"]
)
def test_a_kind_name_with_a_format_character_shows_as_a_visible_escape_on_each_page(
    known, decider, page
):
    call = arrive_with(known, "Pa" + RLO + "y")
    reader = superuser("reader")

    html = client_of(reader).get(reverse(page, args=[call.pk])).content.decode()
    listing = client_of(decider).get(reverse("reststroke_inbox:list")).content.decode()

    assert "Pa\\u202ey" in html
    assert "Pa\\u202ey" in listing
    assert RLO not in html
    assert RLO not in listing
