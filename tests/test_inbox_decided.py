import re
from datetime import timedelta

import pytest
from agents import make_agent
from declarations import OPEN
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from inbox_helpers import arrive, client_of, person
from tools import reviewed_tool

from reststroke.models import Decision

pytestmark = pytest.mark.django_db

ACCEPTED = Decision.Outcome.ACCEPTED
REFUSED = Decision.Outcome.REFUSED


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


def decide_as(user, call, outcome=ACCEPTED, reason="", ago=0):
    return Decision.objects.create(
        call=call,
        outcome=outcome,
        decided_by=user,
        reason=reason,
        decided_at=timezone.now() - timedelta(minutes=ago),
    )


def decided_response(user, settings=None):
    if settings is not None:
        settings.LANGUAGE_CODE = "en"
    response = client_of(user).get(reverse("reststroke_inbox:decided"))
    assert response.status_code == 200
    return response


def test_the_page_lists_the_decisions_of_the_reader_newest_first(known, decider):
    other = person("other")
    older, newer, ruled, theirs = (arrive(known) for _ in range(4))
    decide_as(decider, older, ago=10)
    decide_as(decider, newer, ago=1)
    decide_as(other, theirs)
    Decision.objects.create(call=ruled, outcome=ACCEPTED, rule="48213")

    rows = decided_response(decider).context["rows"]

    assert [row.decision.call_id for row in rows] == [newer.pk, older.pk]


def test_an_acceptance_shows_a_dash_and_a_refusal_its_reason_in_visible_form(
    known, decider, settings
):
    accepted, refused = arrive(known), arrive(known)
    decide_as(decider, accepted, ACCEPTED, ago=2)
    decide_as(decider, refused, REFUSED, "no" + chr(0x202E) + "way", ago=1)

    rows = decided_response(decider, settings).context["rows"]

    assert [row.reason for row in rows] == ["no\\u202eway", ""]
    cells = re.findall(r"<td>([^<]*)</td>", decided_response(decider).content.decode())
    assert "—" in cells
    assert "no\\u202eway" in cells


def test_the_tab_shows_to_a_person_who_may_decide_and_is_the_current_page(
    known, decider, settings
):
    page = decided_response(decider, settings).content.decode()

    assert re.search(
        rf'<a class="reststroke-tab" href="{reverse("reststroke_inbox:decided")}"'
        r' aria-current="page">Decided</a>',
        page,
    )
    viewer = decided_response(person("viewer"), settings).content.decode()
    assert ">Decided</a>" not in viewer


def test_a_person_who_lost_the_right_still_sees_their_past_decisions(known, decider):
    call = arrive(known)
    decide_as(decider, call)
    decider.groups.clear()

    rows = decided_response(decider).context["rows"]

    assert [row.decision.call_id for row in rows] == [call.pk]


def test_the_number_of_queries_does_not_grow_with_the_number_of_rows(known, decider):
    def count():
        client = client_of(decider)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse("reststroke_inbox:decided"))
        return len(queries)

    decide_as(decider, arrive(known))
    one = count()
    for _ in range(4):
        decide_as(decider, arrive(known), REFUSED, "reason")

    assert count() == one


def test_the_list_has_one_hundred_rows_to_a_page(known, decider):
    call = arrive(known)
    Decision.objects.bulk_create(
        Decision(call=call, outcome=ACCEPTED, decided_by=decider) for _ in range(101)
    )

    first = decided_response(decider).context["rows"]
    second = (
        client_of(decider)
        .get(reverse("reststroke_inbox:decided"), {"page": 2})
        .context["rows"]
    )

    assert (len(first), len(second)) == (100, 1)
