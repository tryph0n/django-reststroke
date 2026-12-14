import re
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from tools import person

from reststroke.models import Agent, AgentSession, Call
from reststroke.utils.fingerprint import compute_fingerprint

DEADLINE = datetime(2026, 1, 2, 4, 4, 5, 6, tzinfo=timezone(timedelta(hours=1)))

BASE = {
    "tool": "search",
    "server": "docs",
    "arguments": {"a": "x", "b": [1, 2]},
    "requester": "7",
    "message": "m",
    "justification": "j",
    "evidence": "e",
    "deadline": DEADLINE,
}


def fingerprint(**changes):
    return compute_fingerprint(**{**BASE, **changes})


def test_known_vector():
    result = compute_fingerprint(
        tool="search",
        server="docs",
        arguments={"b": [1, 2.5, True, None, "é"], "a": "x"},
        requester="7",
        message="m",
        justification="j",
        evidence="e",
        deadline=DEADLINE,
    )
    assert result == "790fb5c9a50636d0b5d53e5df37c1fb21de731d65d76817d9e8ba2a8ab2e01aa"


def test_key_order_does_not_matter():
    first = fingerprint(arguments={"a": {"x": 1, "y": 2}, "b": 3})
    second = fingerprint(arguments={"b": 3, "a": {"y": 2, "x": 1}})
    assert first == second


@pytest.mark.parametrize(
    "changes",
    [
        {"tool": "other"},
        {"server": "other"},
        {"arguments": {"a": "y", "b": [1, 2]}},
        {"requester": "8"},
        {"message": "n"},
        {"justification": "k"},
        {"evidence": "f"},
        {"deadline": DEADLINE + timedelta(microseconds=1)},
    ],
)
def test_each_input_changes_the_result(changes):
    assert fingerprint(**changes) != fingerprint()


def test_no_deadline_differs_from_a_deadline():
    assert fingerprint(deadline=None) != fingerprint()


def test_same_instant_in_two_zones():
    paris = DEADLINE
    utc = DEADLINE.astimezone(UTC)
    assert paris.utcoffset() != utc.utcoffset()
    assert fingerprint(deadline=paris) == fingerprint(deadline=utc)


def test_naive_datetime_is_refused():
    with pytest.raises(ValueError, match="naive"):
        fingerprint(deadline=datetime(2026, 1, 2))


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_non_finite_float_is_refused(value):
    with pytest.raises(ValueError, match="NaN or an infinite"):
        fingerprint(arguments={"a": value})


def test_non_str_key_is_refused():
    with pytest.raises(TypeError):
        fingerprint(arguments={1: "x"})


def test_unknown_type_is_refused():
    with pytest.raises(TypeError):
        fingerprint(arguments={"a": object()})


def test_integral_floats_equal_ints():
    assert fingerprint(arguments=1.0) == fingerprint(arguments=1)
    assert fingerprint(arguments=-0.0) == fingerprint(arguments=0)
    assert fingerprint(arguments=1e16) == fingerprint(arguments=10**16)
    assert fingerprint(arguments=1e22) == fingerprint(arguments=10**22)


@pytest.mark.parametrize(
    ("received", "stored"),
    [(1e23, 10**23), (1.5e300, 15 * 10**299)],
    ids=["1e23", "1.5e300"],
)
def test_a_large_float_equals_the_integer_that_the_database_stores(received, stored):
    assert fingerprint(arguments=received) == fingerprint(arguments=stored)


def test_decimal_equals_its_string():
    assert fingerprint(arguments={"a": Decimal("1.10")}) == fingerprint(
        arguments={"a": "1.10"}
    )


def test_non_finite_decimal_is_refused():
    with pytest.raises(ValueError, match="NaN or an infinite"):
        fingerprint(arguments=Decimal("NaN"))


def test_tuple_equals_list():
    assert fingerprint(arguments=(1, (2, 3))) == fingerprint(arguments=[1, [2, 3]])


def test_bool_is_not_an_int():
    assert fingerprint(arguments=True) != fingerprint(arguments=1)


def test_lone_surrogate_gives_a_result():
    assert re.fullmatch(r"[0-9a-f]{64}", fingerprint(message="\ud800"))


def test_fingerprint_survives_a_database_round_trip(db):
    requester = person("requester")
    agent = Agent.objects.create(name="agent")
    session = AgentSession.objects.create(agent=agent, reference="session-1")
    call = Call.objects.create(
        agent=agent,
        requester=requester,
        tool_name="search",
        server_name="docs",
        arguments={"z": {"b": 1e16, "a": [-0.0, 2.0]}, "a": "café été"},
        requester_message="mé",
        justification="j",
        evidence="e",
        session=session,
        origin_reference="origin-1",
        deadline=DEADLINE,
    )
    call.fingerprint = call.compute_fingerprint()
    call.save()
    stored = call.fingerprint
    call.refresh_from_db()
    assert call.compute_fingerprint() == stored


@pytest.mark.parametrize("number", [1e23, 1.5e300, 1e16, 1e22, 0.1, -0.0, 7], ids=repr)
def test_a_number_keeps_its_fingerprint_after_a_database_round_trip(db, number):
    agent = Agent.objects.create(name="agent")
    session = AgentSession.objects.create(agent=agent, reference="session-1")
    call = Call.objects.create(
        agent=agent,
        requester=person("requester"),
        tool_name="search",
        server_name="docs",
        arguments={"n": number},
        session=session,
        origin_reference="origin-1",
    )
    received = call.compute_fingerprint()
    call.save()
    call.refresh_from_db()
    assert call.compute_fingerprint() == received
