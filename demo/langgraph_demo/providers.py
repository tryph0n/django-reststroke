"""The model providers of the demo, their settings and the log lines of their errors.

Nothing here imports a package of a model provider: each provider is one entry
of ``PROVIDERS``, in a module of its own (``anthropic_provider``) that holds its
package, its client and the classification of its errors. Another provider is
one new module and one new entry, with its host in the allow list of the egress
proxy (``demo/egress_proxy/proxy.py``) and its key file in ``compose.real.yaml``.
The agents, their graph and the code that calls the gate do not change.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from demo_language import pgettext
from langchain_core.language_models.chat_models import BaseChatModel

# The settings, read in the environment of the container.
PROVIDER_SETTING = "DEMO_MODEL_PROVIDER"
MODEL_SETTING = "DEMO_MODEL"
KEY_FILE_SETTING = "DEMO_MODEL_KEY_FILE"

# The setting value that keeps the scripted models of the demo, with no key.
SCRIPTED = "scripted"

MAX_MODEL_LENGTH = 64
MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]*")
MAX_KEY_BYTES = 512
KEY_TEXT = re.compile(r"[\x21-\x7e]+")


class Cause(Enum):
    """The cause of a failed model request that the log line names."""

    REFUSED = "refused"
    LIMIT = "limit"
    BILLING = "billing"
    UNKNOWN_MODEL = "unknown_model"
    RATE_LIMIT = "rate_limit"
    UNREACHABLE = "unreachable"
    OTHER = "other"


@dataclass(frozen=True)
class Provider:
    """One model provider.

    Attributes:
        label: the name in the log lines.
        default_model: the model of the agents when ``DEMO_MODEL`` is not set.
        key_file: where the Compose secret of the key is mounted.
        build: return the chat model for a model name and a key.
        classify: return the cause of an error of a request (OTHER for a
            provider error with no cause of its own), or None for an error
            that is not the provider's.
    """

    label: str
    default_model: str
    key_file: str
    build: Callable[[str, str], BaseChatModel]
    classify: Callable[[Exception], Cause | None]


class ModelUnavailable(Exception):
    """The model of the run cannot be built; the message is the log line."""


def _templates() -> dict[Cause, str]:
    """Return the log line of each cause, as a template, in the language of the start."""
    return {
        Cause.REFUSED: pgettext(
            "log line",
            "Model key refused by %(label)s: check the key in the file %(path)s. "
            "The program stops.",
        ),
        Cause.LIMIT: pgettext(
            "log line",
            "Spending limit reached at %(label)s (workspace or organisation): "
            "the request is refused. The program stops.",
        ),
        Cause.BILLING: pgettext(
            "log line",
            "Billing refused by %(label)s: check the credit and the payment "
            "details of the organisation. The program stops.",
        ),
        Cause.UNKNOWN_MODEL: pgettext(
            "log line",
            "Model %(model)s unknown to %(label)s: correct the setting "
            "%(setting)s (typing error or retired model). The program stops.",
        ),
        Cause.RATE_LIMIT: pgettext(
            "log line",
            "Too many requests sent to %(label)s: wait before running again. "
            "The program stops.",
        ),
        Cause.UNREACHABLE: pgettext(
            "log line",
            "%(label)s unreachable: the request did not succeed (network, "
            "egress proxy or service). The program stops.",
        ),
        Cause.OTHER: pgettext(
            "log line",
            "Error from %(label)s (status %(status)s): the program stops, "
            "the detail is in the answer of the service.",
        ),
    }


def _setting_line(name: str, problem: str) -> str:
    return pgettext(
        "log line", "Invalid model setting: %(name)s %(problem)s. The program stops."
    ) % {"name": name, "problem": problem}


def registry() -> dict[str, Provider]:
    """Return the providers by name."""
    from langgraph_demo.anthropic_provider import ANTHROPIC

    return {"anthropic": ANTHROPIC}


def chosen(environ: dict[str, str]) -> tuple[str, Provider | None]:
    """Return the name of the chosen provider and its entry (None for the scripted models)."""
    name = environ.get(PROVIDER_SETTING) or SCRIPTED
    if name == SCRIPTED:
        return name, None
    providers = registry()
    if name not in providers:
        choices = ", ".join([SCRIPTED, *sorted(providers)])
        raise ModelUnavailable(
            _setting_line(
                PROVIDER_SETTING,
                pgettext("log line", "must be one of: %(choices)s")
                % {"choices": choices},
            )
        )
    return name, providers[name]


def model_name(provider: Provider, environ: dict[str, str]) -> str:
    """Return the model name of the setting, bounded, or the default of the provider."""
    name = environ.get(MODEL_SETTING) or provider.default_model
    if len(name) > MAX_MODEL_LENGTH or not MODEL_NAME.fullmatch(name):
        raise ModelUnavailable(
            _setting_line(
                MODEL_SETTING,
                pgettext(
                    "log line",
                    "must have 1 to %(max)d characters (letters, digits, '.', '_', "
                    "':' and '-')",
                )
                % {"max": MAX_MODEL_LENGTH},
            )
        )
    return name


def read_key(path: str) -> str:
    """Read the key of the file at ``path``; the key is never logged.

    The whitespace around the key is dropped, so the newline that
    ``printf '%s\\n'`` writes is allowed; the key itself holds none.
    """
    try:
        with Path(path).open("rb") as file:
            data = file.read(MAX_KEY_BYTES + 3)
    except OSError as error:
        raise ModelUnavailable(
            pgettext(
                "log line",
                "Model key not found: the file %(path)s is missing or not readable. "
                "The program stops.",
            )
            % {"path": path}
        ) from error
    try:
        key = data.decode("ascii").strip()
    except UnicodeDecodeError:
        key = ""
    if (
        len(data) > MAX_KEY_BYTES + 2
        or len(key) > MAX_KEY_BYTES
        or not KEY_TEXT.fullmatch(key)
    ):
        raise ModelUnavailable(
            pgettext(
                "log line",
                "Model key invalid: the file %(path)s must hold one key of 1 to "
                "%(max)d visible characters. The program stops.",
            )
            % {"path": path, "max": MAX_KEY_BYTES}
        )
    return key


def build_model(environ: dict[str, str]) -> BaseChatModel | None:
    """Return the real chat model of the settings, or None for the scripted models.

    Raises:
        ModelUnavailable: a setting is invalid or the key file is missing or invalid.
    """
    _, provider = chosen(environ)
    if provider is None:
        return None
    name = model_name(provider, environ)
    key = read_key(environ.get(KEY_FILE_SETTING) or provider.key_file)
    return provider.build(name, key)


def error_line(error: Exception, environ: dict[str, str]) -> str | None:
    """Return the log line of an error of a model request, or None.

    ``environ`` is the one that built the model, so its settings are valid.
    None means that the error is not the provider's, so the caller lets it
    through.
    """
    _, provider = chosen(environ)
    if provider is None:
        return None
    cause = provider.classify(error)
    if cause is None:
        return None
    line = _templates()[cause]
    return line % {
        "label": provider.label,
        "path": environ.get(KEY_FILE_SETTING) or provider.key_file,
        "model": model_name(provider, environ),
        "setting": MODEL_SETTING,
        "status": getattr(error, "status_code", pgettext("log line", "unknown")),
    }
