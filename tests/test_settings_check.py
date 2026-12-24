import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured
from sign_in_checks import BACKENDS, CHECK, IDP, LOCAL, SHARED

from reststroke.settings_check import check_settings

NAN = float("nan")
INF = float("inf")

GOOD_VALUES = [
    ("RESTSTROKE_DEADLINE_SECONDS", 0),
    ("RESTSTROKE_DEADLINE_SECONDS", 315360000),
    ("RESTSTROKE_OUTCOME_SECONDS", 315360000),
    ("RESTSTROKE_REMINDER_SECONDS", 0),
    ("RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT", 0),
    ("RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT", 10**12),
    ("RESTSTROKE_REFUSAL_SIGNAL", True),
    ("RESTSTROKE_REFUSAL_SIGNAL", False),
]

BAD_SECONDS = [315360001, -1, 1.5, "86400", True, None, NAN, INF]


def bad_values():
    for value in BAD_SECONDS:
        yield "RESTSTROKE_DEADLINE_SECONDS", value
    yield "RESTSTROKE_OUTCOME_SECONDS", "86400"
    yield "RESTSTROKE_REMINDER_SECONDS", 315360001
    for value in (-1, "1000", 1.5, True, NAN):
        yield "RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT", value
    for value in ("False", "True", 0, 1, None, ""):
        yield "RESTSTROKE_REFUSAL_SIGNAL", value


@pytest.fixture
def unset(settings):
    for name in {name for name, _ in GOOD_VALUES}:
        if hasattr(settings, name):
            delattr(settings, name)


def test_unset_settings_pass(unset):
    check_settings()


@pytest.mark.parametrize(("name", "value"), GOOD_VALUES)
def test_a_value_in_the_range_passes(unset, settings, name, value):
    setattr(settings, name, value)
    check_settings()


@pytest.mark.parametrize(
    ("name", "value"), list(bad_values()), ids=lambda case: repr(case)
)
def test_a_bad_value_stops_the_start_with_the_name_of_the_setting(
    unset, settings, name, value
):
    setattr(settings, name, value)
    with pytest.raises(ImproperlyConfigured, match=name):
        check_settings()


def test_the_message_of_the_flag_says_true_or_false(unset, settings):
    settings.RESTSTROKE_REFUSAL_SIGNAL = "False"
    with pytest.raises(ImproperlyConfigured, match="must be True or False"):
        check_settings()


@pytest.mark.parametrize(
    ("line", "fails"),
    [
        ("", False),
        ('RESTSTROKE_DEADLINE_SECONDS = "86400"', True),
        ("RESTSTROKE_REFUSAL_SIGNAL = 0", True),
    ],
    ids=["good", "bad-number", "bad-flag"],
)
def test_a_wsgi_application_does_not_build_with_a_bad_value(tmp_path, line, fails):
    (tmp_path / "bad_settings.py").write_text(
        f"from testproject.settings import *\n{line}\n"
    )
    tests = Path(__file__).parent
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "bad_settings",
        "PYTHONPATH": os.pathsep.join([str(tmp_path), str(tests)]),
    }
    result = subprocess.run(
        [sys.executable, "-c", "from testproject.wsgi import application"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode != 0) == fails
    if fails:
        assert "ImproperlyConfigured" in result.stderr


@pytest.mark.parametrize(
    "value",
    [[], (), "backend.Path", "", [""], [1], None, 5],
    ids=repr,
)
def test_the_backends_that_open_the_pages_are_a_non_empty_list_of_paths(
    settings, value
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = value

    with pytest.raises(
        ImproperlyConfigured, match="RESTSTROKE_PERSON_SIGN_IN_BACKENDS"
    ):
        check_settings()


@pytest.mark.parametrize("value", ["", None, 5, ["a.b"]], ids=repr)
def test_the_check_of_the_sign_in_way_is_a_dotted_path(settings, value):
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = value

    with pytest.raises(ImproperlyConfigured, match="RESTSTROKE_PERSON_SIGN_IN_CHECK"):
        check_settings()


def test_a_backend_that_is_not_in_the_authentication_backends_stops_the_start(
    settings,
):
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = [IDP]
    settings.AUTHENTICATION_BACKENDS = [LOCAL]

    with pytest.raises(ImproperlyConfigured, match="AUTHENTICATION_BACKENDS"):
        check_settings()


def test_a_check_of_the_sign_in_way_that_cannot_be_imported_stops_the_start(settings):
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = "no.such.module.function"

    with pytest.raises(ImproperlyConfigured, match="cannot be imported"):
        check_settings()


def test_the_settings_of_the_sign_in_ways_pass_with_good_values(settings):
    settings.AUTHENTICATION_BACKENDS = BACKENDS
    settings.RESTSTROKE_PERSON_SIGN_IN_BACKENDS = (IDP, SHARED)
    settings.RESTSTROKE_PERSON_SIGN_IN_CHECK = CHECK

    check_settings()


TARGET_SETTINGS = ["RESTSTROKE_TARGET_VISIBILITY", "RESTSTROKE_TARGET_VERSION"]


@pytest.mark.parametrize("name", TARGET_SETTINGS)
@pytest.mark.parametrize(
    ("value", "match"),
    [
        pytest.param(CHECK, "must be a dict", id="not-a-dict"),
        pytest.param({"docs/search": None}, "docs/search", id="not-a-text"),
        pytest.param({"docs/search": ""}, "docs/search", id="empty-text"),
        pytest.param(
            {"docs/search": "no.such.module.function"},
            "docs/search.*cannot be imported",
            id="cannot-be-imported",
        ),
    ],
)
def test_a_bad_function_of_a_target_setting_stops_the_start_naming_setting_and_tool(
    settings, name, value, match
):
    setattr(settings, name, value)

    with pytest.raises(ImproperlyConfigured, match=f"{name}.*{match}"):
        check_settings()


@pytest.mark.parametrize("name", TARGET_SETTINGS)
@pytest.mark.parametrize(
    "value",
    [{}, {"docs/search": CHECK}, {"no/such_tool": CHECK}],
    ids=["empty", "importable", "key-names-no-tool"],
)
def test_a_target_setting_that_is_empty_or_imports_still_starts(settings, name, value):
    setattr(settings, name, value)

    check_settings()
