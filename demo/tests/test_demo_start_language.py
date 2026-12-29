"""The variable DEMO_LANGUAGE: its error, and the texts of the commands."""

import os
import subprocess
import sys
from importlib.util import find_spec
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from django.utils import translation

DEMO = Path(__file__).resolve().parents[1]
ERROR = "DEMO_LANGUAGE must be 'fr' or 'en'"


def run_demo(*args, language):
    # The LangGraph program imports the example of the repository, which the
    # demo tests have on their path (pytest.toml) and a program does not.
    env = {
        **os.environ,
        "DJANGO_DEBUG": "true",
        "PYTHONPATH": str(DEMO.parent / "examples"),
    }
    env.pop("DEMO_LANGUAGE", None)
    if language is not None:
        env["DEMO_LANGUAGE"] = language
    return subprocess.run(
        [sys.executable, *args],
        check=False,
        cwd=DEMO,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


@pytest.mark.parametrize(
    "program",
    [
        pytest.param(["-c", "import config.settings"], id="web-app"),
        pytest.param(["-m", "demo_tools"], id="tool-server"),
        pytest.param(["-m", "scripted_agent"], id="scripted-agent"),
        pytest.param(
            ["-m", "langgraph_demo"],
            id="langgraph-agent",
            marks=pytest.mark.skipif(
                find_spec("langgraph") is None,
                reason="run with `uv run --locked --group example`",
            ),
        ),
    ],
)
def test_an_unknown_value_stops_each_program_with_an_error_that_names_the_variable(
    program,
):
    done = run_demo(*program, language="de")

    assert done.returncode != 0
    assert ERROR in done.stderr
    assert "'de'" in done.stderr


@pytest.mark.parametrize("language", [None, "", "  "])
def test_an_absent_or_empty_value_gives_french(language):
    done = run_demo(
        "-c",
        "import config.settings as s; print(s.DEMO_LANGUAGE, s.LANGUAGE_COOKIE_NAME)",
        language=language,
    )

    assert done.stdout.split() == ["fr", "django_language_fr"]


def test_a_program_without_django_reads_the_french_catalog_and_imports_no_django():
    done = run_demo(
        "-c",
        "import sys, demo_language as d; "
        "print(d.gettext('Account %(role)s ready.'), 'django' in sys.modules)",
        language="fr",
    )

    assert done.stdout.strip() == "Compte %(role)s prêt. False"


@pytest.mark.django_db
def test_the_output_of_a_command_is_in_the_language_of_the_start(english_demo):
    out = StringIO()

    with translation.override("fr"):
        call_command("seed_demo", stdout=out)

    assert out.getvalue().startswith("Demo ready: ")


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("command", "args", "message"),
    [
        pytest.param(
            "add_totp_factor",
            ["nobody@acme.example"],
            "nobody@acme.example: no account has this address.",
            id="add-totp-factor",
        ),
        pytest.param(
            "demo_tools_account",
            ["--role=Bad-Name"],
            "Invalid account name: Bad-Name",
            id="demo-tools-account",
        ),
    ],
)
def test_an_error_of_a_command_is_in_english_in_an_english_demo(
    english_demo, command, args, message
):
    with translation.override("fr"), pytest.raises(CommandError) as error:
        call_command(command, *args)

    assert str(error.value) == message
