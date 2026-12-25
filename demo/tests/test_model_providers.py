import ast
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip(
    "langchain_anthropic", reason="run with `--group example --extra gate`"
)

from langgraph_demo.anthropic_provider import classify
from langgraph_demo.models import explain_error, model_for
from langgraph_demo.profiles import PROFILES, SUPPORT
from langgraph_demo.providers import (
    MAX_KEY_BYTES,
    MAX_MODEL_LENGTH,
    Cause,
    ModelUnavailable,
)
from model_helpers import CONNECTION, KEY, REAL, real_env, status_error

ROOT = Path(__file__).resolve().parents[2]


def test_a_real_model_gets_the_default_model_or_the_setting_and_the_key_of_the_file(
    tmp_path,
):
    profile = PROFILES[SUPPORT]

    default = model_for(profile, real_env(tmp_path))
    chosen = model_for(profile, real_env(tmp_path, DEMO_MODEL="claude-other-1"))

    assert default.model == "claude-haiku-5-5"
    assert chosen.model == "claude-other-1"
    assert default.anthropic_api_key.get_secret_value() == KEY


@pytest.mark.parametrize("environ", [{}, {"DEMO_MODEL_PROVIDER": "scripted"}])
def test_the_scripted_model_stays_the_default_and_needs_no_key_file(environ):
    assert type(model_for(PROFILES[SUPPORT], environ)).__name__ == "SupportModel"


@pytest.mark.parametrize(
    ("setting", "text"),
    [
        ({"DEMO_MODEL_PROVIDER": "other"}, "DEMO_MODEL_PROVIDER"),
        ({"DEMO_MODEL": "a" * (MAX_MODEL_LENGTH + 1)}, "DEMO_MODEL"),
        ({"DEMO_MODEL": "claude haiku"}, "DEMO_MODEL"),
        ({"DEMO_MODEL": "-claude"}, "DEMO_MODEL"),
    ],
    ids=["provider", "model-too-long", "model-with-space", "model-starts-with-dash"],
)
def test_a_wrong_setting_stops_the_run_with_a_french_line_that_names_it(
    tmp_path, setting, text
):
    environ = {**real_env(tmp_path), **setting}

    with pytest.raises(ModelUnavailable, match=f"Réglage du modèle invalide : {text}"):
        model_for(PROFILES[SUPPORT], environ)


def test_a_model_name_of_the_longest_length_is_accepted(tmp_path):
    name = "a" * MAX_MODEL_LENGTH

    model = model_for(PROFILES[SUPPORT], real_env(tmp_path, DEMO_MODEL=name))

    assert model.model == name


@pytest.mark.parametrize(
    ("key", "ok"),
    [
        ("k" * MAX_KEY_BYTES, True),
        ("k" * MAX_KEY_BYTES + "\n", True),
        ("k" * MAX_KEY_BYTES + "\r\n", True),
        (f"  {KEY}\n", True),
        ("k" * (MAX_KEY_BYTES + 1), False),
        ("\n", False),
        ("two words", False),
        (b"\xff\xfe", False),
    ],
    ids=[
        "longest",
        "longest-with-newline",
        "longest-with-crlf",
        "spaces-around",
        "too-long",
        "empty",
        "inner-space",
        "not-ascii",
    ],
)
def test_the_key_file_holds_one_visible_key_of_bounded_size(tmp_path, key, ok):
    environ = real_env(tmp_path, key)

    if ok:
        model = model_for(PROFILES[SUPPORT], environ)
        assert model.anthropic_api_key.get_secret_value() == key.strip()
    else:
        with pytest.raises(ModelUnavailable, match="Clé du modèle invalide") as error:
            model_for(PROFILES[SUPPORT], environ)
        assert "kkkkkkkkkk" not in str(error.value)


def test_a_missing_key_file_names_the_file_in_the_line(tmp_path):
    path = tmp_path / "gone.key"

    with pytest.raises(ModelUnavailable, match="Clé du modèle introuvable") as error:
        model_for(PROFILES[SUPPORT], {**REAL, "DEMO_MODEL_KEY_FILE": str(path)})

    assert str(path) in str(error.value)


SPEND_400 = (
    "You have reached your specified workspace API usage limits. You will "
    "regain access on 2026-01-01 at 00:00 UTC."
)
SPEND_429 = (
    "You have reached your API usage limits: the monthly spend cap of your "
    "tier is used."
)
SPEND_BODY = {
    "type": "error",
    "error": {
        "type": "rate_limit_error",
        "message": SPEND_429,
        "details": {"error_code": "enforced_spend_limit_reached"},
    },
}


@pytest.mark.parametrize(
    ("error", "cause"),
    [
        (status_error(401), Cause.REFUSED),
        (status_error(403), Cause.REFUSED),
        (status_error(400, SPEND_400), Cause.LIMIT),
        (status_error(429, SPEND_429, SPEND_BODY), Cause.LIMIT),
        (status_error(402, "billing"), Cause.BILLING),
        (status_error(404, "model: nope"), Cause.UNKNOWN_MODEL),
        (status_error(429, "rate limited"), Cause.RATE_LIMIT),
        (status_error(500), Cause.UNREACHABLE),
        (CONNECTION, Cause.UNREACHABLE),
        (status_error(400, "max_tokens is too large"), Cause.OTHER),
        (status_error(413, "too big"), Cause.OTHER),
        (ValueError("a bug"), None),
    ],
    ids=[
        "401",
        "403",
        "400-spend-limit",
        "429-spend-limit-code",
        "402-billing",
        "404-unknown-model",
        "429-rate-limit",
        "5xx",
        "connection",
        "400-other",
        "413",
        "not-the-provider",
    ],
)
def test_the_errors_of_the_provider_give_a_cause_and_the_others_none(error, cause):
    assert classify(error) is cause


@pytest.mark.parametrize(
    ("error", "named"),
    [
        (status_error(401), ["refusée", "/run/secrets/anthropic_key"]),
        (status_error(400, SPEND_400), ["Limite de dépense"]),
        (status_error(402, "billing"), ["Facturation"]),
        (status_error(404, "model: nope"), ["claude-haiku-5-5", "DEMO_MODEL"]),
        (status_error(429, "rate limited"), ["Trop de requêtes"]),
        (CONNECTION, ["injoignable"]),
        (status_error(413, "too big"), ["statut 413"]),
    ],
    ids=[
        "refused",
        "limit",
        "billing",
        "unknown-model",
        "rate-limit",
        "unreachable",
        "other",
    ],
)
def test_each_cause_has_its_french_line_that_names_it(error, named):
    line = explain_error(error, REAL)

    assert "Anthropic" in line
    for word in named:
        assert word in line


def test_the_scripted_mode_and_a_foreign_error_get_no_line():
    assert explain_error(status_error(401), {}) is None
    assert explain_error(ValueError("a bug"), REAL) is None


def test_the_agents_import_no_provider_module_not_even_through_another_module():
    code = (
        "import sys\n"
        f"sys.path[:0] = [{str(ROOT / 'demo')!r}, {str(ROOT / 'examples')!r}]\n"
        "import langgraph_agent.agent, reststroke.gate.agent_side, "
        "langgraph_agent.scripted_model\n"
        "import langgraph_demo.models, langgraph_demo.__main__\n"
        "bad = [m for m in sys.modules if m.split('.')[0] in "
        "('anthropic', 'langchain_anthropic', 'openai', 'langchain_openai')"
        " or m == 'langgraph_demo.anthropic_provider']\n"
        "print(bad)\n"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stdout.strip() == "[]"


def test_only_the_provider_module_imports_a_package_of_a_model_provider():
    # The seam of the real mode: the demo agents and the graph of the example
    # that they run. The recipes of examples/agent_stacks are agent programs of
    # other stacks, whose framework is built on the client of its provider.
    packages = {"anthropic", "langchain_anthropic", "openai", "langchain_openai"}
    importers = set()
    for folder in ("demo", "examples/langgraph_agent"):
        for path in (ROOT / folder).rglob("*.py"):
            if "tests" in path.parts:
                continue
            for node in ast.walk(ast.parse(path.read_text())):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                if any(name.split(".")[0] in packages for name in names):
                    importers.add(path.relative_to(ROOT).as_posix())

    assert importers == {"demo/langgraph_demo/anthropic_provider.py"}
