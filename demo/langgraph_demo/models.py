"""The one place that gives each demo agent its model.

The scripted models need no key and make no request to a provider. A real model
comes here, chosen by a setting, with no change to the agents, their graph or
the code that calls the gate.
"""

from langchain_core.language_models.chat_models import BaseChatModel

from langgraph_demo.profiles import RELANCES, SUPPORT, Profile
from langgraph_demo.scripts import ReminderModel, SupportModel


def model_for(profile: Profile) -> BaseChatModel:
    """Return the chat model of a demo agent."""
    return {SUPPORT: SupportModel, RELANCES: ReminderModel}[profile.name]()
