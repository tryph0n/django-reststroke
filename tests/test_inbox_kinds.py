"""The calls to decide in one table with their kind, and the kind in the decision view."""

import re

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


def arrive_with(known, kind, **changes):
    """Arrive a call that has ``kind`` (a name or None)."""
    call = arrive(**changes)
    Call.objects.filter(pk=call.pk).update(
        kind=KindOfWork.objects.get_or_create(name=kind)[0] if kind else None,
    )
    return call


def page_of(user, query=""):
    response = client_of(user).get(LIST + query)
    assert response.status_code == 200
    return response


def order_of(user, query=""):
    return [row.call.pk for row in page_of(user, query).context["rows"]]


def test_a_kind_of_calls_that_the_person_may_not_decide_shows_no_row(known, decider):
    reviewed_tool(server="docs", name="pay", sends_data_out=False, arguments=OPEN)
    mine = arrive_with(known, "Fetch data")
    arrive_with(known, "Pay", tool="pay")

    assert order_of(decider) == [mine.pk]


@pytest.mark.parametrize("query", ["?sort=nothing", "?sort=action&sort="])
def test_an_unknown_or_repeated_sort_gives_the_page_in_the_default_order(
    known, decider, query
):
    first, second = arrive_with(known, "Pay"), arrive_with(known, "Pay")

    assert order_of(decider, query) == [first.pk, second.pk]


@pytest.mark.parametrize(
    ("query", "sorted_label", "direction"),
    [
        ("", "Expires", "ascending"),
        ("?sort=expires&order=desc", "Expires", "descending"),
        ("?sort=requester", "Requester", "ascending"),
    ],
)
def test_only_the_sorted_header_has_aria_sort_also_on_the_default_page(
    known, decider, settings, query, sorted_label, direction
):
    settings.LANGUAGE_CODE = "en"
    arrive_with(known, "Pay")

    page = page_of(decider, query).content.decode()

    marked = re.findall(r'<th [^>]*aria-sort="(\w+)"><a[^>]*>([^<]*)<', page)
    assert marked == [(direction, sorted_label)]
    assert "aria-sort" not in page.replace(f'aria-sort="{direction}"', "", 1)


@pytest.mark.parametrize(
    "query",
    [
        "",
        "?sort=action&order=desc",
        "?sort=flags",
        "?sort=requester",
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
    known, page
):
    call = arrive_with(known, "Pa" + RLO + "y")
    reader = superuser("reader")

    html = client_of(reader).get(reverse(page, args=[call.pk])).content.decode()

    assert "Pa\\u202ey" in html
    assert RLO not in html
