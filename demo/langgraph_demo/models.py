"""The one place that gives each demo agent its model.

The scripted models need no key and make no request to a provider. The setting
``DEMO_MODEL_PROVIDER`` (``compose.real.yaml`` sets it) chooses a real model
instead, with no change to the agents, their graph or the code that calls the
gate: ``providers`` holds the client, the key and the errors of each provider.
"""

import os

from langchain_core.language_models.chat_models import BaseChatModel

from langgraph_demo.profiles import REMINDERS, SUPPORT, Profile
from langgraph_demo.providers import build_model, error_line
from langgraph_demo.scripts import ReminderModel, SupportModel


def model_for(profile: Profile, environ: dict[str, str] | None = None) -> BaseChatModel:
    """Return the chat model of a demo agent.

    Raises:
        ModelUnavailable: the real model is chosen and its setting or key is wrong.
    """
    real = build_model(os.environ if environ is None else environ)
    if real is not None:
        return real
    return {SUPPORT: SupportModel, REMINDERS: ReminderModel}[profile.name]()


def explain_error(
    error: Exception, environ: dict[str, str] | None = None
) -> str | None:
    """Return the French log line of an error of a model request, or None."""
    return error_line(error, os.environ if environ is None else environ)
