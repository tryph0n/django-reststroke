import re
from datetime import timedelta

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from inbox_helpers import arrive
from requesters import make_known
from tools import client_of, person, search_tool

from reststroke.calls.decisions import decide
from reststroke.content_emptying import empty_content
from reststroke.models import Call, Decision

pytestmark = pytest.mark.django_db

ACCEPTED = Decision.Outcome.ACCEPTED
REFUSED = Decision.Outcome.REFUSED


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    return make_known(tool, call_right=False)


@pytest.fixture
def decider(tool):
    return person("decider", tool)


def decide_as(user, call, outcome=ACCEPTED, reason="", ago=0):
    return Decision.objects.create(
        call=call,
        outcome=outcome,
        decided_by=user,
        reason_code="other" if outcome == REFUSED else "",
        reason=reason,
        decided_at=timezone.now() - timedelta(minutes=ago),
    )


def decided_response(user, settings=None):
    if settings is not None:
        settings.LANGUAGE_CODE = "en"
    response = client_of(user).get(
        reverse("reststroke_inbox:follow_up_view", args=["decided"])
    )
    assert response.status_code == 200
    return response


def test_the_page_lists_the_decisions_of_the_reader_newest_first(known, decider):
    other = person("other")
    older, newer, ruled, theirs = (arrive() for _ in range(4))
    decide_as(decider, older, ago=10)
    decide_as(decider, newer, ago=1)
    decide_as(other, theirs)
    Decision.objects.create(call=ruled, outcome=ACCEPTED, rule="48213")

    rows = decided_response(decider).context["rows"]

    assert [row.call_id for row in rows] == [newer.pk, older.pk]


def test_an_acceptance_shows_a_dash_and_a_refusal_its_reason_in_visible_form(
    known, decider, settings
):
    accepted, refused = arrive(), arrive()
    decide_as(decider, accepted, ACCEPTED, ago=2)
    decide_as(decider, refused, REFUSED, "no" + chr(0x202E) + "way", ago=1)

    rows = decided_response(decider, settings).context["rows"]

    assert [(row.reason, row.details) for row in rows] == [
        ("Other", "no\\u202eway"),
        ("", ""),
    ]
    page = decided_response(decider).content.decode()
    assert 'no<span class="reststroke-escape">\\u202e</span>way' in page


def test_an_emptied_reason_shows_as_the_emptied_text_and_a_reason_that_stays_as_written(
    known, decider, settings
):
    emptied, kept = arrive(), arrive()
    for call in (emptied, kept):
        decide(
            call,
            decider,
            REFUSED,
            "Too late",
            fingerprint=call.compute_fingerprint(),
            reason_code="other",
        )
    before = [
        (row.reason, row.details)
        for row in decided_response(decider, settings).context["rows"]
    ]
    cut = timezone.now() + timedelta(days=2)
    Call.objects.filter(pk=kept.pk).update(deadline=cut + timedelta(days=1))

    empty_content(0, now=cut)
    after = {
        row.call_id: (row.reason, row.details)
        for row in decided_response(decider).context["rows"]
    }

    assert before == [("Other", "Too late"), ("Other", "Too late")]
    assert after == {
        emptied.pk: ("Other", "Details emptied, if there were any."),
        kept.pk: ("Other", "Too late"),
    }


def test_the_view_shows_to_a_person_who_may_decide_and_is_the_current_entry(
    known, decider, settings
):
    page = decided_response(decider, settings).content.decode()

    assert re.search(
        rf'<a class="reststroke-tab" href="{reverse("reststroke_inbox:follow_up")}"'
        r' aria-current="page">Follow-up</a>',
        page,
    )
    assert re.search(r'<a href="[^"]*" aria-current="page">Decided by me', page)
    viewer = client_of(person("viewer")).get(reverse("reststroke_inbox:follow_up"))
    assert "Decided by me" not in viewer.content.decode()


def test_a_person_who_lost_the_right_to_decide_gets_not_found(known, decider):
    decide_as(decider, arrive())
    decider.groups.clear()

    response = client_of(decider).get(
        reverse("reststroke_inbox:follow_up_view", args=["decided"])
    )

    assert response.status_code == 404


def test_the_number_of_queries_does_not_grow_with_the_number_of_rows(known, decider):
    def count():
        client = client_of(decider)
        with CaptureQueriesContext(connection) as queries:
            client.get(reverse("reststroke_inbox:follow_up_view", args=["decided"]))
        return len(queries)

    decide_as(decider, arrive())
    one = count()
    for _ in range(4):
        decide_as(decider, arrive(), REFUSED, "reason")

    assert count() == one


def test_the_list_has_one_hundred_rows_to_a_page(known, decider):
    call = arrive()
    Decision.objects.bulk_create(
        Decision(call=call, outcome=ACCEPTED, decided_by=decider) for _ in range(101)
    )

    first = decided_response(decider).context["rows"]
    second = (
        client_of(decider)
        .get(reverse("reststroke_inbox:follow_up_view", args=["decided"]), {"page": 2})
        .context["rows"]
    )

    assert (len(first), len(second)) == (100, 1)
