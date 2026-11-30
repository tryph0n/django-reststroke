import hashlib

import pytest

from reststroke.utils.characters import kind_of, show_hidden
from reststroke.utils.declaration import check_arguments

RLO = chr(0x202E)
ZWJ = chr(0x200D)
NEWLINE = "\n"
HIDDEN = [0x2065, 0xFFF0, 0xE01F0, 0x3164, 0x034F, 0xFE0F, 0xE0100]
CONTAINERS = ["object", "array", "any"]


def nested(leaf, depth):
    for _ in range(depth):
        leaf = [leaf]
    return leaf


def check(argument_type, value, **keys):
    declaration = {"data": {"type": argument_type, **keys}}
    return check_arguments(declaration, {"data": value})


@pytest.mark.parametrize(
    ("argument_type", "value"),
    [
        ("object", {"k": f"a{RLO}b"}),
        ("object", {f"a{RLO}b": "v"}),
        ("array", ["x", f"a{RLO}b"]),
        ("any", f"a{RLO}b"),
        ("any", {"k": [{"deep": f"a{RLO}b"}]}),
        ("any", {f"a{RLO}b": 1}),
    ],
)
def test_a_text_inside_a_container_argument_is_checked(argument_type, value):
    assert check(argument_type, value) == "character_not_allowed"


@pytest.mark.parametrize("argument_type", CONTAINERS)
@pytest.mark.parametrize(
    ("character", "flag"),
    [(NEWLINE, "allow_control"), (ZWJ, "allow_format"), (RLO, "allow_bidi")],
)
def test_the_matching_flag_lets_a_character_pass_inside_a_container(
    argument_type, character, flag
):
    value = {"k": [f"a{character}b"]} if argument_type != "array" else [f"a{character}"]

    assert check(argument_type, value) == "character_not_allowed"
    assert check(argument_type, value, **{flag: True}) is None


@pytest.mark.parametrize("argument_type", CONTAINERS)
def test_max_length_limits_each_text_not_the_whole_argument(argument_type):
    over = {"k": ["abc", "abcdef"]} if argument_type != "array" else ["abc", "abcdef"]
    at_limit = {"k": ["abcde", "abc"]} if argument_type != "array" else ["abcde", "abc"]

    assert check(argument_type, over, max_length=5) == "text_too_long"
    assert check(argument_type, at_limit, max_length=5) is None


@pytest.mark.parametrize("argument_type", CONTAINERS)
@pytest.mark.parametrize(
    "keys",
    [
        {"max_length": -1},
        {"max_length": "5"},
        {"allow_control": "yes"},
        {"allow_format": 1},
        {"allow_bidi": None},
    ],
)
def test_a_broken_key_on_a_container_argument_is_an_unknown_type(argument_type, keys):
    value = [] if argument_type == "array" else {}

    assert check(argument_type, value, **keys) == "unknown_type"


@pytest.mark.parametrize("code", HIDDEN)
@pytest.mark.parametrize("place", ["string", "object"])
def test_an_invisible_character_is_refused_unless_allow_format(code, place):
    text = f"a{chr(code)}b"
    value = text if place == "string" else {"k": text}

    assert check(place, value) == "character_not_allowed"
    assert check(place, value, allow_format=True) is None


@pytest.mark.parametrize("code", [0x0378, 0x1F600])
def test_other_unassigned_and_emoji_code_points_pass(code):
    assert check("string", f"a{chr(code)}b") is None


def test_a_very_deep_argument_is_checked_with_no_recursion_error():
    assert check("any", nested(f"a{RLO}", 5000)) == "character_not_allowed"


def test_the_refused_characters_are_the_same_on_each_python():
    refused = [
        (code, kind)
        for code in range(0x110000)
        if not 0xD800 <= code <= 0xDFFF and (kind := kind_of(chr(code)))
    ]

    digest = hashlib.sha256(repr(refused).encode()).hexdigest()

    assert digest == "df1a2459bd566d18d641713cdd9fd80575216db337c1e8296f550ae15a192336"


@pytest.mark.parametrize(
    ("character", "shown"),
    [
        (chr(0x0001), "\\u0001"),
        (ZWJ, "\\u200d"),
        (RLO, "\\u202e"),
        (chr(0xE000), "\\ue000"),
        (chr(0xD800), "\\ud800"),
        (chr(0x0378), "\\u0378"),
        (chr(0x00A0), "\\u00a0"),
        (chr(0xFFFF), "\\uffff"),
        (chr(0xE0100), "\\U000e0100"),
        (chr(0x10FFFF), "\\U0010ffff"),
        (" ", " "),
        ("\u00e9", "\u00e9"),
    ],
)
def test_a_hidden_character_shows_as_an_escape(character, shown):
    assert show_hidden(f"a{character}b") == f"a{shown}b"
