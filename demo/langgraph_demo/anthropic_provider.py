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

# The 429 of the monthly spend cap of the tier carries this code in
# ``error.details``; the SDK class for it is absent in the lowest supported
# version, so the code is read from the body. The 400 of a workspace or
# organization spend limit has no code: its message says "usage limits".
SPEND_LIMIT_CODE = "enforced_spend_limit_reached"
LIMIT_TEXT = "usage limit"


def build(model: str, key: str) -> BaseChatModel:
    """Return the Claude chat model for ``model`` and ``key``."""
    return ChatAnthropic(
        model=model,
        api_key=SecretStr(key),
        timeout=REQUEST_TIMEOUT,
        max_retries=MAX_RETRIES,
    )


def error_code(error: anthropic.APIStatusError) -> str | None:
    """Return ``error.details.error_code`` of the body of an error, or None."""
    body = error.body
    detail = body.get("error") if isinstance(body, dict) else None
    details = detail.get("details") if isinstance(detail, dict) else None
    code = details.get("error_code") if isinstance(details, dict) else None
    return code if isinstance(code, str) else None


def classify(error: Exception) -> Cause | None:
    """Return the cause of an error of an Anthropic request, or None for another error."""
    if isinstance(
        error, anthropic.AuthenticationError | anthropic.PermissionDeniedError
    ):
        return Cause.REFUSED
    if isinstance(error, anthropic.APIStatusError):
        status = error.status_code
        if error_code(error) == SPEND_LIMIT_CODE or (
            status == 400 and LIMIT_TEXT in str(error).lower()
        ):
            return Cause.LIMIT
        if status == 402:
            return Cause.BILLING
        if status == 404:
            return Cause.UNKNOWN_MODEL
        if status == 429:
            return Cause.RATE_LIMIT
        if status >= 500:
            return Cause.UNREACHABLE
        return Cause.OTHER
    if isinstance(error, anthropic.APIConnectionError):
        return Cause.UNREACHABLE
    if isinstance(error, anthropic.APIError):
        return Cause.OTHER
    return None


ANTHROPIC = Provider(
    label="Anthropic",
    default_model="claude-haiku-5-5",
    key_file="/run/secrets/anthropic_key",
    build=build,
    classify=classify,
)
