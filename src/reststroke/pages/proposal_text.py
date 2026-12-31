"""The sentences of a proposed rule: the rule, what it would do, and what it leaves out.

A proposal is one of four kinds: accept or refuse, on one value of one argument
or on every call. Each kind has its sentences here, and no page writes its own.
A sentence that quotes a name or a value is a list of parts, so that a page shows
it apart from the words. The texts keep each hidden character as a visible escape
(``show_hidden()``).
"""

from django.utils.translation import gettext, ngettext

from reststroke.models import Rule
from reststroke.pages.text_parts import Part, parts_of
from reststroke.rules.proposals import Proposal
from reststroke.utils.characters import show_hidden


def proposal_sentence(tool_name: str, proposal: Proposal) -> list[Part]:
    """Return the rule of the proposal as one sentence.

    Args:
        tool_name: The tool as shown, "server/name", its hidden characters
            already escaped.
        proposal: The proposal.
    """
    names = {
        "tool": tool_name,
        "arg": show_hidden(proposal.argument),
        "value": show_hidden(proposal.value),
    }
    accepts = proposal.effect == Rule.Effect.ACCEPT
    if proposal.argument:
        text = (
            gettext("Accept %(tool)s when %(arg)s is exactly %(value)s")
            if accepts
            else gettext("Refuse %(tool)s when %(arg)s is exactly %(value)s")
        )
    else:
        text = (
            gettext("Accept %(tool)s, for all calls")
            if accepts
            else gettext("Refuse %(tool)s, for all calls")
        )
    return parts_of(text, names)


def proposal_effect(proposal: Proposal) -> list[Part]:
    """Return what the rule would do, in one sentence."""
    names = {"arg": show_hidden(proposal.argument)}
    accepts = proposal.effect == Rule.Effect.ACCEPT
    if proposal.argument:
        text = (
            gettext(
                "Accept the calls whose %(arg)s has exactly this value, "
                "whatever the other values"
            )
            if accepts
            else gettext("Refuse the calls whose %(arg)s has exactly this value")
        )
    else:
        text = (
            gettext("Accept every call to this tool, whatever its values")
            if accepts
            else gettext("Refuse every call to this tool")
        )
    return parts_of(text, names)


def proposal_consequences(proposal: Proposal) -> list[list[Part]]:
    """Return the sentences under "what it would do", in their order.

    Only an "accept" proposal on one argument speaks of the other arguments,
    because the rule does not look at them: the names that changed from call to
    call, or that the other values were always the same, and nothing when the
    calls have no other argument.
    """
    total = len(proposal.calls)
    if proposal.effect == Rule.Effect.REFUSE:
        if proposal.argument:
            return [[Part(gettext("Any other value goes by the other rules."))]]
        return [
            [
                Part(
                    gettext(
                        "Every new call would be refused: a rule that refuses comes "
                        "before all the others."
                    )
                )
            ]
        ]
    if not proposal.argument:
        return [
            [
                Part(
                    gettext(
                        "Nobody would read these calls any more. "
                        "A rule with a limit lets less through."
                    )
                )
            ]
        ]
    count = [Part(str(total))]
    lines = []
    if proposal.varied:
        text = ngettext(
            "Across these %(n)s calls, %(names)s changed from call to call: "
            "the rule would not look at it.",
            "Across these %(n)s calls, %(names)s changed from call to call: "
            "the rule would not look at them.",
            len(proposal.varied),
        )
        names: list[Part] = []
        for name in proposal.varied:
            names += [Part(", ")] if names else []
            names.append(Part(show_hidden(name), True))
        lines.append(parts_of(text, {"n": count, "names": names}))
    elif proposal.has_others:
        text = gettext(
            "Across these %(n)s calls, the other values were always the same. "
            "The rule would also let different values through."
        )
        lines.append(parts_of(text, {"n": count}))
    lines.append([Part(gettext("Nobody would read these calls any more."))])
    return lines


def proposal_source(proposal: Proposal) -> str:
    """Return where the proposal comes from: the number of calls and their outcome."""
    total = len(proposal.calls)
    if proposal.effect == Rule.Effect.ACCEPT:
        return ngettext(
            "From %(total)s call accepted by a person",
            "From %(total)s calls accepted by persons",
            total,
        ) % {"total": total}
    return ngettext(
        "From %(total)s call refused by a person",
        "From %(total)s calls refused by persons",
        total,
    ) % {"total": total}
