"""What makes each demo agent: its name, its key, its requester and its request."""

from collections.abc import Callable
from dataclasses import dataclass

from demo_language import pgettext
from scripted_agent.script import requester_message

SUPPORT = "assistant-support"
REMINDERS = "assistant-reminders"


@dataclass(frozen=True)
class Profile:
    """One demo agent, as the seed of the demo creates it (billing/demo_data.py).

    The keys are not secrets: the demo runs only on this machine. They are
    copied here because this program runs with no Django.
    """

    name: str
    key: str
    requester: str
    ask: Callable[[], str]

    @property
    def request(self) -> str:
        """The request of the agent, in the language of the start."""
        return self.ask()


def reminders_request() -> str:
    """Return what the requester asks of the agent that sends reminders."""
    return pgettext(
        "stored text", "List the late invoices and send a reminder for each one."
    )


PROFILES = {
    profile.name: profile
    for profile in (
        Profile(
            SUPPORT,
            "demo-agent-key-not-a-secret",
            "alice@acme.example",
            requester_message,
        ),
        # Bob is in the groups support (the right to make calls to each tool)
        # and billing_managers (he sees each invoice).
        Profile(
            REMINDERS,
            "demo-second-agent-key-not-a-secret",
            "bob@acme.example",
            reminders_request,
        ),
    )
}
