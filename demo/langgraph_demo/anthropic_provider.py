"""The Anthropic provider: the only module of the demo that imports its packages.

The client goes through the HTTPS proxy of the environment (``HTTPS_PROXY``,
which ``compose.real.yaml`` sets on the agents): the egress proxy is the only
route out of the agents.
"""

import anthropic
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import SecretStr

from langgraph_demo.providers import Cause, Provider

REQUEST_TIMEOUT = 60.0
MAX_RETRIES = 2

# A spend limit of the workspace answers 400 (or 429, or 402), with a text that
# says so: only these texts tell it from another bad request.
LIMIT_TEXTS = ("usage limit", "spend limit", "credit balance")


def build(model: str, key: str) -> BaseChatModel:
    """Return the Claude chat model for ``model`` and ``key``."""
    return ChatAnthropic(
        model=model,
        api_key=SecretStr(key),
        timeout=REQUEST_TIMEOUT,
        max_retries=MAX_RETRIES,
    )


def classify(error: Exception) -> Cause | None:
    """Return the cause of an error of an Anthropic request, or None."""
    if isinstance(
        error, anthropic.AuthenticationError | anthropic.PermissionDeniedError
    ):
        return Cause.REFUSED
    if isinstance(error, anthropic.APIStatusError):
        text = str(error).lower()
        if error.status_code == 402 or (
            error.status_code in (400, 429) and any(t in text for t in LIMIT_TEXTS)
        ):
            return Cause.LIMIT
        if error.status_code == 429 or error.status_code >= 500:
            return Cause.UNREACHABLE
        return None
    if isinstance(error, anthropic.APIConnectionError):
        return Cause.UNREACHABLE
    return None


ANTHROPIC = Provider(
    label="Anthropic",
    default_model="claude-haiku-5-5",
    key_file="/run/secrets/anthropic_key",
    build=build,
    classify=classify,
)
