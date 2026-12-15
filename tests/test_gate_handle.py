import base64
from datetime import UTC, datetime
from unittest.mock import patch

import pytest
from cryptography.exceptions import UnsupportedAlgorithm

from reststroke.gate import handle as handle_module
from reststroke.gate.__main__ import main
from reststroke.gate.handle import (
    content_digest,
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


@pytest.mark.parametrize("index", [0, 1, 12, 13, 60, 132])
def test_a_handle_with_one_changed_byte_is_unknown(index):
    # 0: format byte, 1 and 12: nonce, 13 and 60: ciphertext, 132: tag
    assert open_handle(SECRET, change_byte(make(), index)) is None


def test_a_handle_of_another_secret_is_unknown():
    assert open_handle(bytes(32), make()) is None


def test_a_handle_has_one_length_whatever_the_call_id():
    assert len(make("1")) == len(make("x" * 32)) == 178


def test_two_seals_of_the_same_values_differ():
    assert make() != make()


def test_a_handle_of_a_past_second_keeps_its_value_to_the_second():
    opened = open_handle(SECRET, make(deadline=datetime(1970, 1, 1, tzinfo=UTC)))
    assert opened.deadline == datetime(1970, 1, 1, tzinfo=UTC)


def bad_handles():
    good = make()
    last = good[-1]
    other_bits = ALPHABET[
        (ALPHABET.index(last) + 1) % 16 + ALPHABET.index(last) // 16 * 16
    ]
    return {
        "not a string": 12345,
        "bytes": good.encode(),
        "none": None,
        "one shorter": good[:-1],
        "one longer": good + "A",
        "plus": "+" + good[1:],
        "slash": "/" + good[1:],
        "equal": good[:-1] + "=",
        "unused bits": good[:-1] + other_bits,
        "empty": "",
    }


@pytest.mark.parametrize("name", list(bad_handles()))
def test_a_value_that_is_no_handle_is_unknown(name):
    assert open_handle(SECRET, bad_handles()[name]) is None


@pytest.mark.parametrize(
    "call_id", ["", "x" * 33, "é" * 17, "a\0b"], ids=["empty", "33", "33-utf8", "nul"]
)
def test_the_seal_refuses_a_call_id_that_does_not_fit(call_id):
    with pytest.raises(ValueError, match="call id"):
        make(call_id)


def test_the_content_digest_changes_with_each_part():
    base = {"server": "docs", "tool": "read", "arguments": {"a": 1}, "requester": "ann"}
    digests = {content_digest(**base)}
    for name, value in (
        ("server", "mail"),
        ("tool", "write"),
        ("arguments", {"a": 2}),
        ("requester", "bob"),
    ):
        digests.add(content_digest(**{**base, name: value}))
    assert len(digests) == 5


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
    assert "\n" not in str(stopped.value)
