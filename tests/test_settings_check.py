import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.core.exceptions import ImproperlyConfigured

from reststroke.settings_check import MAX_SECONDS, check_settings

NAN = float("nan")
INF = float("inf")

GOOD_VALUES = [
    ("RESTSTROKE_DEADLINE_SECONDS", 0),
    ("RESTSTROKE_DEADLINE_SECONDS", 315360000),
    ("RESTSTROKE_OUTCOME_SECONDS", 0),
    ("RESTSTROKE_OUTCOME_SECONDS", 315360000),
    ("RESTSTROKE_REMINDER_SECONDS", 0),
    ("RESTSTROKE_REMINDER_SECONDS", 315360000),
    ("RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT", 0),
    ("RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT", 10**12),
    ("RESTSTROKE_REFUSAL_SIGNAL", True),
    ("RESTSTROKE_REFUSAL_SIGNAL", False),
]

BAD_SECONDS = [315360001, -1, 1.5, "86400", True, None, NAN, INF]


def bad_values():
    for name in (
        "RESTSTROKE_DEADLINE_SECONDS",
        "RESTSTROKE_OUTCOME_SECONDS",
        "RESTSTROKE_REMINDER_SECONDS",
    ):
        for value in BAD_SECONDS:
            yield name, value
    for value in (-1, "1000", 1.5, True, NAN):
        yield "RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT", value
    for value in ("False", "True", 0, 1, None, ""):
        yield "RESTSTROKE_REFUSAL_SIGNAL", value


@pytest.fixture
def unset(settings):
    for name in {name for name, _ in GOOD_VALUES}:
        if hasattr(settings, name):
            delattr(settings, name)


def test_the_ceiling_is_ten_years():
    assert MAX_SECONDS == 315360000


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
        f"from config.settings import *\n{line}\n"
    )
    demo = Path(__file__).parent.parent / "demo"
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "bad_settings",
        "PYTHONPATH": os.pathsep.join([str(tmp_path), str(demo)]),
    }
    result = subprocess.run(
        [sys.executable, "-c", "from config.wsgi import application"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (result.returncode != 0) == fails
    if fails:
        assert "ImproperlyConfigured" in result.stderr
