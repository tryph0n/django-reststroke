import re
from datetime import UTC, date, datetime, timedelta

import pytest
from arrival_requests import arrival_answer
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from requesters import make_known
from rules import (
    activate,
    activate_after_the_first_read,
    hidden_inputs,
    propose,
    rule_form,
    rule_in_force,
    text_in_force,
    two_authors,
    unsaved_rule,
    waiting_rule,
    waiting_text,
)
from tools import client_of, search_tool, staff

from reststroke.models import Call, Rule, RuleVersion
from reststroke.rules.evaluation import evaluate_rules
from reststroke.statuses import CallStatus

pytestmark = pytest.mark.django_db

ACCEPT = Rule.Effect.ACCEPT
REFUSE = Rule.Effect.REFUSE
START = date(2026, 7, 10)
END = date(2026, 7, 12)


@pytest.fixture
def tool():
    return search_tool()


@pytest.fixture
def known(tool):
    make_known(tool)


@pytest.fixture
def people():
    return two_authors()


def at(monkeypatch, moment):
    monkeypatch.setattr(timezone, "now", lambda: moment)


def arrive(gate, n=1):
    body = arrival_answer(
        gate, arguments={"query": "été"}, origin_reference=f"origin-{n}"
    )
    return body["answer"]


@pytest.mark.parametrize(
    ("moment", "answer"),
    [
        pytest.param(
            datetime(2026, 7, 9, 21, 59, 59, tzinfo=UTC), "pending", id="before start"
        ),
        pytest.param(
            datetime(2026, 7, 9, 22, 0, 0, tzinfo=UTC), "yes", id="start is included"
        ),
        pytest.param(
            datetime(2026, 7, 12, 21, 59, 59, tzinfo=UTC), "yes", id="end is included"
        ),
        pytest.param(
            datetime(2026, 7, 12, 22, 0, 0, tzinfo=UTC), "pending", id="after end"
        ),
    ],
)
def test_a_rule_has_effect_from_midnight_of_its_start_to_midnight_after_its_end(
    gate, known, tool, monkeypatch, moment, answer
):
    """The limits are midnights of Paris, not of UTC (the day of the host)."""
    rule_in_force(tool, ACCEPT, start_date=START, end_date=END)
    at(monkeypatch, moment)

    assert arrive(gate) == answer


def test_a_clock_that_passes_midnight_during_an_arrival_shows_the_day_that_decided(
    gate, known, tool, monkeypatch
):
    """The first reading is the one of the arrival; later readings are a day on."""
    rule_in_force(tool, ACCEPT, start_date=START, end_date=END, daily_budget=5)
    last_second = datetime(2026, 7, 12, 21, 59, 59, tzinfo=UTC)
    readings = iter([last_second])
    after_midnight = last_second + timedelta(seconds=2)
    monkeypatch.setattr(timezone, "now", lambda: next(readings, after_midnight))

    assert arrive(gate) == "yes"

    call = Call.objects.get()
    assert call.created_at == last_second
    assert call.decisions.get().decided_at == last_second
    assert {entry.created_at for entry in call.audit_entries.all()} == {last_second}


@pytest.mark.parametrize(
    ("start", "end", "today", "has_effect"),
    [
        pytest.param(None, None, date(2026, 7, 11), True, id="no dates"),
        pytest.param(START, None, date(2026, 7, 9), False, id="open end, before"),
        pytest.param(START, None, date(2030, 1, 1), True, id="open end, after start"),
        pytest.param(None, END, date(2026, 7, 13), False, id="open start, after"),
        pytest.param(None, END, date(2000, 1, 1), True, id="open start, before end"),
        pytest.param(END, END, END, True, id="one day"),
    ],
)
def test_a_rule_outside_its_dates_is_as_if_it_were_absent(
    start, end, today, has_effect
):
    rule = unsaved_rule(REFUSE, pk=1, start_date=start, end_date=end)

    outcome = evaluate_rules(
        [rule],
        {},
        frozenset(),
        today,
        sends_data_out=False,
        to_review=False,
        approvals_needed=1,
    )

    assert (outcome.rule is rule) == has_effect
    if not has_effect:
        assert (outcome.status, outcome.reason_code) == (CallStatus.PENDING, "")


def test_a_rule_that_fails_outside_its_dates_does_not_stop_an_accept_rule():
    failing = unsaved_rule(ACCEPT, pk=1, argument="query", end_date=END)
    accepting = unsaved_rule(ACCEPT, pk=2)

    outcome = evaluate_rules(
        [failing, accepting],
        {"query": 1},
        frozenset(),
        date(2026, 7, 13),
        sends_data_out=False,
        to_review=False,
        approvals_needed=1,
    )

    assert (outcome.status, outcome.rule) == (CallStatus.ACCEPTED, accepting)


@pytest.mark.parametrize(
    ("first_read", "locked", "answer", "version"),
    [
        pytest.param(
            {"end_date": None},
            {"end_date": date(2026, 7, 11)},
            "pending",
            None,
            id="ended",
        ),
        pytest.param(
            {"end_date": date(2026, 7, 11)},
            {"end_date": None},
            "yes",
            2,
            id="back in dates",
        ),
    ],
)
def test_the_dates_of_the_locked_row_decide(
    gate, known, tool, people, monkeypatch, first_read, locked, answer, version
):
    """A rule with a budget is judged as locked, not as first read (#192)."""
    at(monkeypatch, datetime(2026, 7, 12, 12, tzinfo=UTC))
    rule = waiting_rule(tool, daily_budget=5)
    propose(rule, people[0], **first_read)
    activate(rule, people[1])
    rule.refresh_from_db()
    propose(rule, people[0], **locked)
    activate_after_the_first_read(monkeypatch, rule, people[1])

    assert arrive(gate) == answer
    assert Call.objects.get().audit_entries.get().rule_version == version


def test_a_change_of_the_dates_decides_no_call_until_a_second_person_activates_it(
    gate, known, tool, people, monkeypatch
):
    at(monkeypatch, datetime(2026, 7, 11, 12, tzinfo=UTC))
    rule = waiting_rule(tool)
    propose(rule, people[0])
    activate(rule, people[1])
    rule.refresh_from_db()
    assert arrive(gate, 1) == "yes"

    propose(rule, people[0], end_date=date(2026, 7, 10))
    assert arrive(gate, 2) == "yes"
    activate(rule, people[1])
    assert arrive(gate, 3) == "pending"

    cited = [
        Call.objects.get(origin_reference=f"origin-{n}")
        .audit_entries.get()
        .rule_version
        for n in (1, 2, 3)
    ]
    assert cited == [1, 1, None]
    assert [
        (v.number, v.start_date, v.end_date) for v in RuleVersion.objects.all()
    ] == [
        (1, None, None),
        (2, None, date(2026, 7, 10)),
    ]


WRITER_PERMISSIONS = ("add_rule", "change_rule", "view_rule", "view_ruleversion")


def test_the_admin_refuses_an_end_before_the_start_in_french(tool):
    writer = client_of(staff("writer", WRITER_PERMISSIONS, right_on=tool))

    response = writer.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(tool, start_date="2026-07-12", end_date="2026-07-11"),
    )

    assert response.status_code == 200
    assert not Rule.objects.exists()
    assert "La date de fin ne peut pas précéder la date de début." in response.text


@pytest.mark.parametrize(
    ("start", "end"),
    [("2026-07-12", "2026-07-12"), ("2026-07-12", ""), ("", "2026-07-11")],
    ids=["one day", "no end", "no start"],
)
def test_the_admin_accepts_a_pair_of_dates_that_is_not_reversed(tool, start, end):
    writer = client_of(staff("writer", WRITER_PERMISSIONS, right_on=tool))

    response = writer.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(tool, start_date=start, end_date=end),
    )

    assert response.status_code == 302
    assert waiting_text(Rule.objects.get())["end_date"] == (
        date.fromisoformat(end) if end else None
    )


def test_the_dates_go_from_the_form_through_the_activation_page_to_the_version_list(
    tool,
):
    writer = client_of(staff("writer", WRITER_PERMISSIONS, right_on=tool))
    second = client_of(staff("second", WRITER_PERMISSIONS, right_on=tool))
    writer.post(
        reverse("admin:reststroke_rule_add"),
        rule_form(tool, start_date="2026-07-10", end_date="2026-07-12"),
    )
    rule = Rule.objects.get()
    url = reverse("admin:reststroke_rule_activate", args=[rule.pk])

    sent = hidden_inputs(second.get(url).text)
    response = second.post(url, sent)

    assert response.status_code == 302
    rule.refresh_from_db()
    stored = text_in_force(rule)
    assert (stored["start_date"], stored["end_date"]) == (START, END)
    version = RuleVersion.objects.get()
    assert (version.start_date, version.end_date) == (START, END)
    listing = second.get(reverse("admin:reststroke_ruleversion_changelist")).text
    assert gettext("start date").capitalize() in listing
    assert "10 juillet 2026" in listing
    assert "12 juillet 2026" in listing


@pytest.mark.parametrize(
    ("moment", "text", "state"),
    [
        pytest.param(
            datetime(2026, 7, 11, 12, tzinfo=UTC), {}, "Active", id="no dates"
        ),
        pytest.param(
            datetime(2026, 7, 11, 12, tzinfo=UTC),
            {"start_date": date(2026, 7, 11), "end_date": date(2026, 7, 11)},
            "Active",
            id="inside its dates, both limits included",
        ),
        pytest.param(
            datetime(2026, 7, 11, 12, tzinfo=UTC),
            {"end_date": date(2026, 7, 10)},
            "Ended",
            id="end date past",
        ),
        pytest.param(
            datetime(2026, 7, 11, 12, tzinfo=UTC),
            {"start_date": date(2026, 7, 12)},
            "Not yet in force",
            id="start date to come",
        ),
        pytest.param(
            datetime(2026, 7, 11, 22, 30, tzinfo=UTC),
            {"end_date": date(2026, 7, 11)},
            "Ended",
            id="the day is the day of the project, not of UTC",
        ),
        pytest.param(
            datetime(2026, 7, 11, 12, tzinfo=UTC),
            {"mode": Rule.Mode.OBSERVATION},
            "In observation",
            id="observation",
        ),
        pytest.param(
            datetime(2026, 7, 11, 12, tzinfo=UTC),
            {"mode": Rule.Mode.OBSERVATION, "end_date": date(2026, 7, 10)},
            "Ended",
            id="observation outside its dates",
        ),
    ],
)
def test_the_state_of_a_rule_says_if_it_decides_calls_today(
    tool, monkeypatch, moment, text, state
):
    rule = rule_in_force(tool, ACCEPT, **text)
    at(monkeypatch, moment)

    assert str(Rule.objects.get(pk=rule.pk).state) == gettext(state)


def test_the_state_of_a_rule_that_has_ended_keeps_the_mark_of_a_waiting_change(
    tool, people, monkeypatch
):
    at(monkeypatch, datetime(2026, 7, 11, 12, tzinfo=UTC))
    rule = rule_in_force(tool, ACCEPT, end_date=date(2026, 7, 10))
    propose(rule, people[0], end_date=None)

    assert str(Rule.objects.get(pk=rule.pk).state) == gettext(
        "{state}, a change waits"
    ).format(state=gettext("Ended"))


def test_the_rule_list_shows_the_state_of_each_rule_today(tool, monkeypatch):
    at(monkeypatch, datetime(2026, 7, 11, 12, tzinfo=UTC))
    rule_in_force(tool, ACCEPT, end_date=date(2026, 7, 10))
    reader = client_of(staff("reader", WRITER_PERMISSIONS, right_on=tool))

    page = reader.get(reverse("admin:reststroke_rule_changelist")).text

    assert gettext("Ended") in page


DAY_FIELDS = ["daily_budget", "start_date", "end_date"]


def row_of(page, name):
    """Return the block of the row of the field ``name``, not the whole page."""
    for block in page.split('<div class="form-row')[1:]:
        if re.match(rf'[^"]*\bfield-{name}[\s"]', block):
            return block.split("</fieldset>")[0]
    raise AssertionError(f"no row of {name}")


@pytest.fixture
def tokyo_rule(tool, settings):
    """Return a rule with a text in force and a waiting text, in the zone of Tokyo."""
    settings.TIME_ZONE = "Asia/Tokyo"
    rule = rule_in_force(tool, ACCEPT)
    propose(rule, staff("author", WRITER_PERMISSIONS, right_on=tool), effect=ACCEPT)
    return rule


@pytest.mark.parametrize("name", DAY_FIELDS)
@pytest.mark.parametrize("prefix", ["in_force_", "waiting_"])
@pytest.mark.parametrize(
    "permissions",
    [WRITER_PERMISSIONS, ("view_rule",)],
    ids=["may-change", "may-only-view"],
)
def test_each_row_of_a_day_on_the_rule_page_names_the_time_zone(
    tool, tokyo_rule, permissions, prefix, name
):
    reader = client_of(staff("reader", permissions, right_on=tool))

    page = reader.get(
        reverse("admin:reststroke_rule_change", args=[tokyo_rule.pk])
    ).text

    assert "Asia/Tokyo" in row_of(page, f"{prefix}{name}")
    assert "Asia/Tokyo" not in row_of(page, f"{prefix}effect")


@pytest.mark.parametrize("name", DAY_FIELDS)
def test_each_row_of_a_day_on_the_page_of_a_rule_version_names_the_time_zone(
    tool, tokyo_rule, name
):
    version = RuleVersion.objects.get(rule=str(tokyo_rule.pk))
    reader = client_of(staff("reader", ("view_ruleversion",)))

    page = reader.get(
        reverse("admin:reststroke_ruleversion_change", args=[version.pk])
    ).text

    assert "Asia/Tokyo" in row_of(page, name)
    assert "Asia/Tokyo" not in row_of(page, "effect")
