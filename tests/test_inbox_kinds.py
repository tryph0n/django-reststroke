"""The filter of the list by kind of work, and the kind in the decision view."""

import re
from datetime import timedelta

import pytest
from declarations import OPEN
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from inbox_helpers import arrive, url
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


def pk_of(kind):
    return KindOfWork.objects.get(name=kind).pk


def page_of(user, query=""):
    response = client_of(user).get(LIST + query)
    assert response.status_code == 200
    return response


def order_of(user, query=""):
    return [row.call.pk for row in page_of(user, query).context["rows"]]


def filter_of(user, query=""):
    """Return the choices of the filter: the label, the count and if it is current."""
    choices = page_of(user, query).context["kinds"]
    return [(choice.label, choice.count, choice.current) for choice in choices]


def expires_in(call, hours):
    deadline = timezone.now() + timedelta(hours=hours)
    Call.objects.filter(pk=call.pk).update(deadline=deadline)


def test_the_filter_counts_only_the_calls_that_the_person_may_decide(
    known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    reviewed_tool(server="docs", name="pay", sends_data_out=False, arguments=OPEN)
    mine = [arrive_with(known, kind) for kind in ("Zoom", "Échéances", None, "Zoom")]
    for kind in ("Zoom", "Secret kind"):
        arrive_with(known, kind, tool="pay")

    assert filter_of(decider) == [
        ("All", 4, True),
        ("Échéances", 1, False),
        ("No kind", 1, False),
        ("Zoom", 2, False),
    ]
    assert order_of(decider) == [call.pk for call in mine]


def test_each_choice_of_the_filter_shows_its_calls_and_no_address_holds_a_name(
    known, decider
):
    pay, none, again = (arrive_with(known, kind) for kind in ("Pay", None, "Pay"))
    page = page_of(decider)
    everything, paying, without = (choice.url for choice in page.context["kinds"])
    client = client_of(decider)

    def shown(address):
        return [row.call.pk for row in client.get(address).context["rows"]]

    assert shown(paying) == [pay.pk, again.pk]
    assert shown(without) == [none.pk]
    assert shown(everything) == [pay.pk, none.pk, again.pk]
    assert paying == f"{LIST}?kind={pk_of('Pay')}"
    assert not re.search(r'(?:href|action)="[^"]*Pay', page.content.decode())


@pytest.mark.parametrize(
    "value",
    ["", "Pay", "0", "9" * 18, "9" * 40, "{kind}&kind="],
    ids=["empty", "a-name", "zero", "no-such-kind", "too-long", "repeated"],
)
def test_a_value_that_is_no_kind_shows_all_the_calls(known, decider, value):
    pay, other = arrive_with(known, "Pay"), arrive_with(known, None)
    query = "?kind=" + value.format(kind=pk_of("Pay"))

    page = page_of(decider, query)

    assert [row.call.pk for row in page.context["rows"]] == [pay.pk, other.pk]
    assert page.context["kinds"][0].current
    assert url("decision", pay) + '"' in page.content.decode()


def test_the_filter_and_the_sort_keep_each_other(known, decider):
    first, other, last = (arrive_with(known, kind) for kind in ("Pay", "Read", "Pay"))
    for call, hours in ((first, 1), (other, 2), (last, 3)):
        expires_in(call, hours)
    client = client_of(decider)

    sorted_page = client.get(LIST + "?sort=expires&order=desc")
    paying = next(c.url for c in sorted_page.context["kinds"] if c.label == "Pay")
    both = client.get(paying)
    turned = client.get(LIST + both.context["headers"][3].url)

    assert [row.call.pk for row in both.context["rows"]] == [last.pk, first.pk]
    assert [row.call.pk for row in turned.context["rows"]] == [first.pk, last.pk]


def test_a_kind_with_no_call_left_says_so_and_links_to_all_the_calls(
    known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    arrive_with(known, "Pay")
    empty = KindOfWork.objects.create(name="Read")

    page = page_of(decider, f"?kind={empty.pk}")

    html = page.content.decode()
    assert "No call of this kind waits for your decision." in html
    assert f'<a href="{LIST}">See all the calls</a>' in html
    assert page.context["rows"] == []
    assert filter_of(decider, f"?kind={empty.pk}") == [
        ("All", 1, False),
        ("Pay", 1, False),
    ]


START_BUTTON = (
    r'<a class="reststroke-button" href="([^"]*)">Start with the most urgent<'
)


def test_the_most_urgent_call_is_of_the_chosen_kind_and_its_deadline_is_ahead(
    known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    late, other, urgent, later = (
        arrive_with(known, kind) for kind in ("Pay", "Read", "Pay", "Pay")
    )
    for call, hours in ((late, -1), (other, 1), (urgent, 2.01), (later, 3)):
        expires_in(call, hours)
    kind = pk_of("Pay")

    page = page_of(decider, f"?kind={kind}")

    html = page.content.decode()
    assert re.findall(START_BUTTON, html) == [f"{url('decision', urgent)}?kind={kind}"]
    assert "It expires in 2\u00a0hours." in html
    assert [row.call.pk for row in page.context["rows"]] == [
        late.pk,
        urgent.pk,
        later.pk,
    ]


def test_the_list_with_only_passed_deadlines_offers_no_most_urgent_call(
    known, decider, settings
):
    settings.LANGUAGE_CODE = "en"
    late = arrive_with(known, "Pay")
    expires_in(late, -1)

    page = page_of(decider)

    assert [row.call.pk for row in page.context["rows"]] == [late.pk]
    assert not re.search(START_BUTTON, page.content.decode())


def links_of(response):
    """Return the addresses of the links and forms in the content of a page."""
    html = response.content.decode()
    main = html[html.index("<main") : html.index("</main>")]
    return re.findall(r'(?:href|action)="(/[^"]*)"', main.replace("&amp;", "&"))


def test_the_chosen_kind_stays_from_the_list_to_the_last_decision(known, decider):
    """The kind follows a refused form, "Skip", a refusal and an acceptance."""
    first, other, second, third = (
        arrive_with(known, kind) for kind in ("Pay", "Read", "Pay", "Pay")
    )
    kept = f"?kind={pk_of('Pay')}"
    guarded = f"?guarded=1&kind={pk_of('Pay')}"
    client = client_of(decider)

    def sent(name, call, **data):
        data["fingerprint"] = call.compute_fingerprint()
        return client.post(url(name, call) + kept, data, follow=True)

    listed = page_of(decider, kept)
    assert listed.context["rows"][0].url == url("decision", first) + kept

    opened = client.get(url("decision", first) + kept)
    no_reason = sent("refuse", first)
    for page in (opened, no_reason):
        assert {
            LIST + kept,
            url("accept", first) + kept,
            url("refuse", first) + kept,
            url("decision", second) + guarded,
        } <= set(links_of(page))

    refused = sent("refuse", first, reason_code="other", reason="No")
    assert refused.redirect_chain == [(url("decision", second) + guarded, 302)]
    assert url("decision", first) + kept in links_of(refused)

    accepted = sent("accept", second)
    assert accepted.redirect_chain == [(url("decision", third) + guarded, 302)]

    last = sent("accept", third)
    assert last.redirect_chain == [(LIST + kept, 302)]
    assert "Aucun appel de ce type n’attend votre décision." in last.content.decode()
    assert order_of(decider) == [other.pk]


def test_a_decision_with_an_unknown_kind_opens_the_next_call_of_any_kind(
    known, decider
):
    call, other = arrive_with(known, "Pay"), arrive_with(known, "Read")

    response = client_of(decider).post(
        url("accept", call) + "?kind=Pay", {"fingerprint": call.compute_fingerprint()}
    )

    assert response.url == url("decision", other) + "?guarded=1"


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
    "page",
    [
        "reststroke_inbox:list",
        "reststroke_inbox:decision",
        "admin:reststroke_call_refuse",
    ],
)
def test_a_kind_name_with_a_format_character_shows_as_a_visible_escape_on_each_page(
    known, page
):
    call = arrive_with(known, "Pa" + RLO + "y")
    reader = superuser("reader")
    address = LIST if page == "reststroke_inbox:list" else reverse(page, args=[call.pk])

    html = client_of(reader).get(address).content.decode()

    assert "Pa\\u202ey" in html
    assert RLO not in html
