import ast
from pathlib import Path

import pytest

pytest.importorskip("langchain_anthropic", reason="run with `--group example`")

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


@pytest.mark.parametrize(
    "environ", [{}, {"DEMO_MODEL_PROVIDER": ""}, {"DEMO_MODEL_PROVIDER": "scripted"}]
)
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
        ("k" * (MAX_KEY_BYTES - 1) + "\n", True),
        (f"  {KEY}\n", True),
        ("k" * (MAX_KEY_BYTES + 1), False),
        ("", False),
        ("\n", False),
        ("two words", False),
        ("clé-é", False),
        (b"\xff\xfe", False),
    ],
    ids=[
        "longest",
        "longest-with-newline",
        "spaces-around",
        "too-long",
        "empty",
        "newline-only",
        "inner-space",
        "not-ascii",
        "not-text",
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


@pytest.mark.parametrize("kind", ["missing", "directory"])
def test_a_missing_or_unreadable_key_file_names_the_file(tmp_path, kind):
    path = tmp_path / "gone.key"
    if kind == "directory":
        path.mkdir()
    environ = {**REAL, "DEMO_MODEL_KEY_FILE": str(path)}

    with pytest.raises(ModelUnavailable) as error:
        model_for(PROFILES[SUPPORT], environ)

    assert str(error.value) == (
        f"Clé du modèle introuvable : le fichier {path} manque ou n'est pas "
        "lisible, le programme s'arrête."
    )


@pytest.mark.parametrize(
    ("error", "cause"),
    [
        (status_error(401), Cause.REFUSED),
        (status_error(403), Cause.REFUSED),
        (status_error(402), Cause.LIMIT),
        (status_error(400, "Your credit balance is too low"), Cause.LIMIT),
        (status_error(400, "reached your workspace usage limits"), Cause.LIMIT),
        (status_error(429, "workspace spend limit reached"), Cause.LIMIT),
        (status_error(429, "rate limited"), Cause.UNREACHABLE),
        (status_error(500), Cause.UNREACHABLE),
        (status_error(529), Cause.UNREACHABLE),
        (CONNECTION, Cause.UNREACHABLE),
        (status_error(400, "max_tokens is too large"), None),
        (status_error(404), None),
        (ValueError("a bug"), None),
    ],
    ids=[
        "401",
        "403",
        "402",
        "400-credit-balance",
        "400-usage-limit",
        "429-spend-limit",
        "429-rate-limit",
        "500",
        "529",
        "connection",
        "400-other",
        "404",
        "not-the-provider",
    ],
)
def test_the_errors_of_the_provider_give_a_cause_and_the_others_none(error, cause):
    assert classify(error) is cause


@pytest.mark.parametrize(
    ("error", "line"),
    [
        (
            status_error(401),
            (
                "Clé du modèle refusée par Anthropic : vérifiez la clé du fichier "
                "/run/secrets/anthropic_key, le programme s'arrête."
            ),
        ),
        (
            status_error(402),
            (
                "Limite de dépense atteinte chez Anthropic : la requête est refusée, "
                "relevez la limite de l'espace de travail, le programme s'arrête."
            ),
        ),
        (
            CONNECTION,
            (
                "Anthropic injoignable : la requête n'a pas abouti (réseau, proxy de "
                "sortie ou service), le programme s'arrête."
            ),
        ),
    ],
    ids=["refused", "limit", "unreachable"],
)
def test_each_cause_has_its_french_line_and_the_scripted_mode_has_none(error, line):
    assert explain_error(error, REAL) == line
    assert explain_error(error, {}) is None
    assert explain_error(ValueError("a bug"), REAL) is None


def test_only_the_provider_module_imports_a_package_of_a_model_provider():
    packages = {"anthropic", "langchain_anthropic", "openai", "langchain_openai"}
    importers = set()
    for folder in ("demo", "examples"):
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
