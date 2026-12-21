"""Whether a new text of a rule can lower what some call needs (#670, #674)."""

from reststroke.models import RuleText

# The kind of work gives no right and changes no answer of the gate, so a new
# text may change it.
_FREE = ("kind",)
# A new text may keep these fields or raise them, never lower them.
_MAY_GO_UP = ("level", "approvals_needed")


def weaker_fields(in_force: RuleText | None, waiting: RuleText) -> tuple[str, ...]:
    """Return the fields of ``waiting`` that can lower what ``in_force`` asks for.

    A rule asks for something when it gives the calls that it covers a
    sensitivity level above 0 or a number of approvals above 1. A rule that
    asks for neither (no text in force, another effect, the mode "observation",
    level 0 and one approval) has no weaker text: the result is empty. Else the
    text keeps both when each is equal or higher and each other field is the
    same, except the kind of work. A change of another field can lower the level
    or the number of some call, and which calls it lowers depends on calls not
    yet seen, so it counts as weaker: this fails closed. The fields are read from
    ``RuleText.text_field_names()``, so a field added later counts as weaker
    with no change here.

    Args:
        in_force: The text in force, or None when the rule has none.
        waiting: The text that would come into force.

    Returns:
        The names of the fields that make the text weaker, in the order of the
        class; empty when the text is not weaker.
    """
    if (
        in_force is None
        or in_force.mode != RuleText.Mode.ACTIVE
        or not in_force.gives_requirements()
    ):
        return ()
    weaker = []
    for name in RuleText.text_field_names():
        if name in _FREE:
            continue
        before, after = getattr(in_force, name), getattr(waiting, name)
        is_weaker = after < before if name in _MAY_GO_UP else after != before
        if is_weaker:
            weaker.append(name)
    return tuple(weaker)
