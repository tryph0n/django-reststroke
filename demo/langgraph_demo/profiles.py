"""What makes each demo agent: its name, its key, its requester and its request."""

from dataclasses import dataclass

SUPPORT = "assistant-support"
RELANCES = "assistant-relances"


@dataclass(frozen=True)
class Profile:
    """One demo agent, as the seed of the demo creates it (billing/demo_data.py).

    The keys are not secrets: the demo runs only on this machine. They are
    copied here because this program runs with no Django.
    """

    name: str
    key: str
    requester: str
    request: str


PROFILES = {
    profile.name: profile
    for profile in (
        Profile(
            SUPPORT,
            "demo-agent-key-not-a-secret",
            "alice@entreprise.example",
            "Le client se plaint d’une livraison en retard sur la facture "
            "F-2026-001 : propose un avoir.",
        ),
        # Bob is in the groups support (the right to make calls to each tool)
        # and billing_managers (he sees each invoice).
        Profile(
            RELANCES,
            "demo-second-agent-key-not-a-secret",
            "bob@entreprise.example",
            "Liste les factures en retard et envoie une relance pour chacune.",
        ),
    )
}
