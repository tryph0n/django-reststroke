import re
from datetime import datetime

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from inbox_calls import accepted_by
from inbox_helpers import arrive
from requesters import make_known
from tools import client_of, person, search_tool, superuser

from reststroke.calls.decisions import decide
from reststroke.models import Call, Decision, TeamManager

pytestmark = pytest.mark.django_db

ACCEPTED = Decision.Outcome.ACCEPTED
REFUSED = Decision.Outcome.REFUSED
URL = reverse("reststroke_inbox:team_counts")


@pytest.fixture(autouse=True)
def counts_on(settings):
    settings.RESTSTROKE_DECISION_COUNTS = True
    settings.LANGUAGE_CODE = "en"


@pytest.fixture
def call():
    make_known(search_tool(), call_right=False)
    return arrive()


@pytest.fixture
def team():
    return Group.objects.create(name="sales")


@pytest.fixture
def boss(team):
    user = person("boss")
    TeamManager.objects.create(person=user, group=team)
    return user


def paris(*args):
    return datetime(*args, tzinfo=timezone.get_default_timezone())


def decide_at(user, call, moment, outcome=ACCEPTED):
    return Decision.objects.create(
        call=call, outcome=outcome, decided_by=user, decided_at=moment
    )


def shown(reader, first="2026-03-10", last="2026-03-10", **extra):
    return client_of(reader).get(URL, {"first": first, "last": last, **extra})


def rows_of(reader, **period):
    response = shown(reader, **period)
    assert response.status_code == 200
    return [
        (row.user.get_username(), row.accepted, row.refused)
        for row in response.context["rows"]
    ]


@pytest.mark.parametrize(
    "value",
    [
        pytest.param(None, id="unset"),
        pytest.param(False, id="false"),
        pytest.param("False", id="text-false"),
    ],
)
def test_with_the_setting_not_true_a_superuser_and_a_manager_get_not_found_and_no_tab(
    value, settings, boss, call
):
    if value is None:
        del settings.RESTSTROKE_DECISION_COUNTS
    else:
        settings.RESTSTROKE_DECISION_COUNTS = value
    admin = superuser("admin")

    for reader in (boss, admin):
        assert shown(reader).status_code == 404
        tabs = client_of(reader).get(reverse("reststroke_inbox:mine")).context["tabs"]
        assert URL not in [tab.url for tab in tabs]


def test_a_reader_who_manages_no_team_gets_not_found_and_no_tab_even_as_a_member(team):
    member = person("member", groups=[team])

    assert shown(member).status_code == 404
    tabs = client_of(member).get(reverse("reststroke_inbox:mine")).context["tabs"]
    assert URL not in [tab.url for tab in tabs]


@pytest.mark.parametrize("kind", ["manager", "superuser"])
def test_a_manager_and_an_active_superuser_get_the_page_and_its_current_tab(
    kind, boss, team
):
    person("ann", groups=[team])
    reader = boss if kind == "manager" else superuser("admin")

    page = shown(reader).content.decode()

    assert re.search(
        rf'<a class="reststroke-tab" href="{URL}" aria-current="page">'
        r"Decision counts</a>",
        page,
    )


def test_each_member_who_decided_shows_with_counts_and_a_person_outside_the_teams_does_not(
    boss, team, call
):
    ann, bob = person("ann", groups=[team]), person("bob", groups=[team])
    person("idle", groups=[team])
    outsider = person("outsider")
    noon = paris(2026, 3, 10, 12)
    decide_at(ann, call, noon)
    decide_at(ann, call, noon, REFUSED)
    decide_at(ann, call, noon, REFUSED)
    decide_at(bob, call, noon)
    decide_at(outsider, call, noon)

    assert rows_of(boss) == [("ann", 1, 2), ("bob", 1, 0)]


def test_a_call_that_needs_two_approvals_counts_one_acceptance_and_one_refusal(
    boss, team, call
):
    Call.objects.filter(pk=call.pk).update(approvals_needed=2)
    ann = person("ann", call.tool, groups=[team])
    bob = person("bob", call.tool, groups=[team])
    today = timezone.localdate().isoformat()
    accepted_by(call, ann)
    decide(call, bob, REFUSED, "no", fingerprint=call.compute_fingerprint())

    assert rows_of(boss, first=today, last=today) == [("ann", 1, 0), ("bob", 0, 1)]


def test_only_the_decisions_of_the_period_by_a_person_count_with_the_bounds_in_time_zone(
    boss, team, call
):
    ann = person("ann", groups=[team])
    Decision.objects.create(call=call, outcome=ACCEPTED, rule="48213")
    for moment in (
        paris(2026, 3, 9, 23, 59, 59),
        paris(2026, 3, 11, 0, 0, 0),
    ):
        decide_at(ann, call, moment)
    decide_at(ann, call, paris(2026, 3, 10, 0, 0, 0))
    decide_at(ann, call, paris(2026, 3, 10, 23, 59, 59))

    with timezone.override("Pacific/Kiritimati"):
        assert rows_of(boss) == [("ann", 2, 0)]


def test_a_period_of_several_days_includes_both_days(boss, team, call):
    ann = person("ann", groups=[team])
    for day in (9, 10, 11, 12):
        decide_at(ann, call, paris(2026, 3, day, 12))

    assert rows_of(boss, first="2026-03-10", last="2026-03-11") == [("ann", 2, 0)]


@pytest.mark.parametrize(
    "period",
    [
        pytest.param({"first": "2026-03-10"}, id="no-period-or-last-day"),
        pytest.param({"first": "yesterday", "last": "2026-03-10"}, id="unparsable"),
        pytest.param({"first": "2026-03-11", "last": "2026-03-10"}, id="reversed"),
        pytest.param(
            {"first": "2026-03-10", "last": "9999-12-31"}, id="last-day-too-late"
        ),
    ],
)
def test_a_missing_bad_or_reversed_period_gives_the_form_with_an_error_and_no_figure(
    period, boss, team, call
):
    decide_at(person("ann", groups=[team]), call, paris(2026, 3, 10, 12))

    response = client_of(boss).get(URL, period)

    assert response.status_code == 200
    assert response.context["form"].errors
    assert response.context["rows"] == []
    assert response.context["period"] is None
    assert "errorlist" in response.content.decode()


def test_a_user_name_shows_its_hidden_characters_as_visible_escapes(boss, team, call):
    decide_at(
        person("a" + chr(0x202E) + "b", groups=[team]), call, paris(2026, 3, 10, 12)
    )

    page = shown(boss).content.decode()

    assert "<td>a\\u202eb</td>" in page


def test_the_number_of_queries_does_not_grow_with_the_number_of_persons(
    boss, team, call
):
    def count():
        client = client_of(boss)
        with CaptureQueriesContext(connection) as queries:
            client.get(URL, {"first": "2026-03-10", "last": "2026-03-10"})
        return len(queries)

    decide_at(person("p0", groups=[team]), call, paris(2026, 3, 10, 12))
    one = count()
    for number in range(1, 5):
        decide_at(person(f"p{number}", groups=[team]), call, paris(2026, 3, 10, 12))

    assert count() == one


def test_the_pages_keep_the_period(boss, team, call):
    Decision.objects.bulk_create(
        Decision(
            call=call,
            outcome=ACCEPTED,
            decided_by=person(f"p{number:03}", groups=[team]),
            decided_at=paris(2026, 3, 10, 12),
        )
        for number in range(101)
    )

    response = shown(boss)

    assert len(response.context["rows"]) == 100
    assert 'href="?first=2026-03-10&amp;last=2026-03-10&amp;page=2"' in (
        response.content.decode()
    )
    assert len(shown(boss, page=2).context["rows"]) == 1


def test_the_last_day_before_the_end_of_the_calendar_gives_the_counts(boss, team):
    person("ann", groups=[team])

    response = shown(boss, first="9999-12-30", last="9999-12-30")

    assert response.status_code == 200
    assert response.context["rows"] == []
    assert response.context["period"]["last"].isoformat() == "9999-12-30"
