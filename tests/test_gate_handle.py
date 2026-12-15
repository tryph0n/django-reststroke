import base64
from datetime import UTC, datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from cryptography.exceptions import UnsupportedAlgorithm

from reststroke.gate import handle as handle_module
from reststroke.gate.__main__ import main
from reststroke.gate.handle import (
    content_digest,
    handle_deadline,
    open_handle,
    owner_digest,
    seal,
)

SECRET = bytes(range(32))
OWNER = bytes([1]) * 32
CONTENT = bytes([2]) * 32
DEADLINE = datetime(2026, 12, 15, 10, 30, 45, 987654, tzinfo=UTC)
ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def make(call_id="17", secret=SECRET, deadline=DEADLINE):
    return seal(
        secret, call_id=call_id, owner=OWNER, content=CONTENT, deadline=deadline
    )


def change_byte(handle, index):
    raw = bytearray(base64.urlsafe_b64decode(handle + "=="))
    raw[index] ^= 1
    return base64.urlsafe_b64encode(bytes(raw)).rstrip(b"=").decode()


@pytest.mark.parametrize("call_id", ["7", "é" * 16, "x" * 32], ids=["1", "16-2", "32"])
def test_a_sealed_handle_opens_to_its_four_values(call_id):
    opened = open_handle(SECRET, make(call_id))
    assert opened is not None
    assert opened.call_id == call_id
    assert opened.owner_digest == OWNER
    assert opened.content_digest == CONTENT
    assert opened.deadline == datetime(2026, 12, 15, 10, 30, 45, tzinfo=UTC)


@pytest.mark.parametrize(
    ("index", "secret"),
    [(0, SECRET), (1, SECRET), (13, SECRET), (132, SECRET), (None, bytes(32))],
    ids=["format", "nonce", "ciphertext", "tag", "other-secret"],
)
def test_a_handle_changed_or_of_another_secret_is_unknown(index, secret):
    handle = make() if index is None else change_byte(make(), index)
    assert open_handle(secret, handle) is None


def test_a_handle_has_one_length_whatever_the_call_id():
    assert len(make("1")) == len(make("x" * 32)) == 178


def test_two_seals_of_the_same_values_differ():
    assert make() != make()


@pytest.mark.parametrize(
    ("deadline", "opened"),
    [
        (datetime(1970, 1, 1, tzinfo=UTC), datetime(1970, 1, 1, tzinfo=UTC)),
        (
            datetime(9999, 12, 31, 23, 59, 59, 999999, tzinfo=UTC),
            datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC),
        ),
    ],
    ids=["first-second-of-1970", "last-second-of-9999"],
)
def test_a_deadline_at_a_limit_opens_to_its_second(deadline, opened):
    assert open_handle(SECRET, make(deadline=deadline)).deadline == opened


def test_the_deadline_that_the_gate_shows_is_the_second_that_the_handle_keeps():
    assert handle_deadline(DEADLINE) == open_handle(SECRET, make()).deadline


@pytest.mark.parametrize(
    "deadline",
    [
        datetime(2026, 12, 15, 10),
        datetime(1969, 12, 31, 23, 59, 59, 999999, tzinfo=UTC),
        datetime(9999, 12, 31, 19, 0, tzinfo=timezone(timedelta(hours=-5))),
    ],
    ids=["naive", "before-1970", "after-9999-utc"],
)
def test_the_seal_refuses_a_deadline_that_does_not_fit(deadline):
    with pytest.raises(ValueError, match="deadline"):
        make(deadline=deadline)


def bad_handles():
    good = make()
    last = good[-1]
    other_bits = ALPHABET[
        (ALPHABET.index(last) + 1) % 16 + ALPHABET.index(last) // 16 * 16
    ]
    return {
        "shorter": good[:-1],
        "longer": good + "A",
        "plus": "+" + good[1:],
        "slash": "/" + good[1:],
        "equal": good[:-1] + "=",
        "unused bits": good[:-1] + other_bits,
    }


@pytest.mark.parametrize("name", list(bad_handles()))
def test_a_text_that_is_no_handle_is_unknown(name):
    assert open_handle(SECRET, bad_handles()[name]) is None


def test_a_value_that_is_not_a_string_is_unknown():
    assert open_handle(SECRET, make().encode()) is None


@pytest.mark.parametrize(
    "call_id", ["", "x" * 33, "é" * 17, "a\0b"], ids=["empty", "33", "33-utf8", "nul"]
)
def test_the_seal_refuses_a_call_id_that_does_not_fit(call_id):
    with pytest.raises(ValueError, match="call id"):
        make(call_id)


BASE = {"server": "docs", "tool": "read", "arguments": {"a": 1}, "requester": "ann"}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("server", "mail"),
        ("tool", "write"),
        ("arguments", {"a": 2}),
        ("requester", "bob"),
    ],
)
def test_the_content_digest_changes_with_each_part(name, value):
    assert content_digest(**{**BASE, name: value}) != content_digest(**BASE)


def test_the_content_digest_uses_the_canonical_form_of_the_fingerprint():
    assert content_digest(**{**BASE, "arguments": {"a": 1e16}}) == content_digest(
        **{**BASE, "arguments": {"a": 10**16}}
    )


def test_the_owner_digest_tells_the_pairs_and_the_modes_apart():
    key = owner_digest(agent_key_hash="h")
    first = owner_digest(agent_key_hash="h", issuer="a", subject="bc")
    second = owner_digest(agent_key_hash="h", issuer="ab", subject="c")
    assert len({key, first, second}) == 3


def test_the_gate_does_not_start_when_the_cipher_is_missing(monkeypatch):
    monkeypatch.setattr("sys.argv", ["gate", "gate.toml"])
    with (
        patch.object(
            handle_module, "AESGCMSIV", side_effect=UnsupportedAlgorithm("no")
        ),
        pytest.raises(SystemExit) as stopped,
    ):
        main()
    assert str(stopped.value).startswith("gate not started: ")
    assert "AES-GCM-SIV" in str(stopped.value)
    assert "\n" not in str(stopped.value)


@pytest.mark.parametrize(
    ("owner", "content"),
    [(bytes(31), CONTENT), (OWNER, bytes(33))],
    ids=["owner-31", "content-33"],
)
def test_the_seal_refuses_a_digest_that_does_not_fit(owner, content):
    with pytest.raises(ValueError, match="digest"):
        seal(SECRET, call_id="1", owner=owner, content=content, deadline=DEADLINE)
