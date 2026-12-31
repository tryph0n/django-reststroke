"""Where a call is on its way: the last three steps that a page of a call draws.

A call goes from the agent to a decision, to the tool, then to its result.
``call_steps()`` reads the status, the decisions, the outcome and the audit entries
of a call, and says for each of the last three steps what a page shows. It is the
one place that does so, and it knows no page: the page adds its links, its forms and
what the reader can do.
"""

from dataclasses import dataclass
from typing import NamedTuple

from django.contrib.auth.models import AbstractUser
from django.utils.text import get_text_list
from django.utils.translation import gettext, pgettext
from django.utils.translation import gettext_lazy as _

from reststroke.calls.arrivals import ARGUMENTS_TOO_DEEP, refusal_entry, refusals_of
from reststroke.calls.decisions import WRONG_VALUE
from reststroke.models import Call, Decision
from reststroke.pages.decision_view import (
    ApprovalState,
    closing_decision,
    decided_by_text,
    decider_names,
    time_text,
)
from reststroke.pages.reasons import page_reason, person_reason
from reststroke.statuses import CallStatus
from reststroke.utils.characters import show_hidden

# The class of a step, by what happened there. The sheet pages.css draws each one.
NOW = "reststroke-is-now"
DONE = "reststroke-is-on"
STOPPED = "reststroke-is-stop"
NEXT = "reststroke-is-next"
NEVER = "reststroke-is-never"

HERE = _("The call is here")
STOPPED_HERE = _("The call stopped here")
LAST_KNOWN = _("Last known step")
FINISHED = _("Finished")


@dataclass(frozen=True)
class Step:
    """One step of a call: the decision, the tool or the result.

    Attributes:
        sign: The name of its drawing in ``reststroke/sign.html``.
        mark: The class that says whether the call passed here, is here, stopped
            here, or did not come here yet or ever.
        title: What happened at this step; "" for the decision of a call that
            waits, which each page words for its reader.
        pin: The text of the panel "the call is here", on the one step where the call
            is; "" on the others.
        broken: Whether the way to this step is cut: the call was accepted, but
            never reached the tool.
        lines: The sentences under the title: who, when, and what reststroke says.
        reason: The reason of the person who refused, in its visible form; "" when
            no person refused.
        agent_got: What the agent gets of ``reason``, "" when nothing is said.
        advice: What the reader can do or expect now, apart from the facts.
    """

    sign: str
    mark: str
    title: str
    pin: str = ""
    broken: bool = False
    lines: tuple[str, ...] = ()
    reason: str = ""
    agent_got: str = ""
    advice: tuple[str, ...] = ()


@dataclass(frozen=True)
class CallSteps:
    """What a page of a call says of its state.

    Attributes:
        line: The state in one line, for the top of the page.
        goes: The title of the part with the arguments. It does not say "went out"
            for a call that never went out.
        goes_note: The words beside that title.
        arguments_kept: False for a call that arrived with arguments nested too
            deep: reststroke stored none, so an empty list would not be true.
        decision: The step of the decision.
        tool: The step of the tool.
        result: The step of the result.
    """

    line: str
    goes: str
    goes_note: str
    arguments_kept: bool
    decision: Step
    tool: Step
    result: Step


class _Reader(NamedTuple):
    """Who reads the steps.

    Attributes:
        user: The person.
        decides_nothing: Whether the page is the one of a requester who may not decide
            the call.
    """

    user: AbstractUser
    decides_nothing: bool


def call_steps(
    call: Call,
    user: AbstractUser,
    approvals: ApprovalState | None = None,
    *,
    decides_nothing: bool = False,
) -> CallSteps:
    """Return where a call is, and what each of its last steps says.

    A call that nobody decided names no person: the step names the rule, or
    reststroke itself when it refused the call by a check of its own. The decision
    comes first, because the refusal by a rule also has an audit entry. Without a
    refusal among the decisions, the audit entry tells when reststroke refused:
    at the arrival, while the call waited, or after its acceptance. A call that lost
    its audit entries keeps its state and loses these times and reasons.

    Args:
        call: The call, with its requester readable, and its ``decisions`` and
            ``audit_entries`` readable in memory (prefetch them to add no query).
        user: The person who reads the page, whose own name is followed by
            "(you)".
        approvals: What ``approval_state()`` gives for a call that waits.
        decides_nothing: True for the page of a requester who may not decide the call:
            the steps then say "a rule", with neither its number nor its version, and
            no advice on the next decision.
    """
    reader = _Reader(user, decides_nothing)
    closing = closing_decision(call)
    if call.status == CallStatus.PENDING:
        return _waiting(call, approvals)
    if call.status == CallStatus.EXPIRED:
        return _expired(call)
    if call.status == CallStatus.FORWARDED:
        return _gone(call, closing, reader)
    if call.status == CallStatus.ACCEPTED:
        return _accepted(call, closing, reader)
    if closing is not None:
        return _refused_by_decision(call, closing, reader)
    return _refused_by_reststroke(call, reader)


def result_title(call: Call) -> str:
    """Return what a page says of the result of a call that went to its tool."""
    if call.outcome == Call.Outcome.SUCCEEDED:
        return pgettext("step of a call", "Succeeded")
    if call.outcome == Call.Outcome.FAILED:
        return pgettext("step of a call", "Failed")
    if call.outcome == Call.Outcome.UNKNOWN:
        return gettext("Unknown result")
    return gettext("Result not known yet")


def tool_text(call: Call) -> str:
    """Return in a few words what the tool did with a call, for a list of calls.

    It reads only the call, so it adds no query for each row. ``call_steps()`` says
    more: when, and why a call never went out.
    """
    if call.status == CallStatus.FORWARDED:
        return result_title(call)
    if call.status == CallStatus.PENDING or (
        call.status == CallStatus.ACCEPTED and not call.deadline_passed()
    ):
        return gettext("Not gone out yet")
    return gettext("Nothing went out")


def call_again_advice(
    call: Call, closing: Decision | None, reader: AbstractUser
) -> tuple[str, ...]:
    """Return how to have a refused call made again, or nothing.

    Nobody can take back a refusal, so the agent makes a new call. The advice is
    only for a refusal by a person: a rule, or a check of reststroke, would refuse
    the new call too. An emptied call holds nothing that the agent could send again.

    Args:
        call: The call.
        closing: What ``closing_decision()`` gives for the call.
        reader: The person who reads the page. The requester speaks to the agent,
            any other person goes through the requester.
    """
    if (
        call.status != CallStatus.REFUSED
        or call.content_emptied_at is not None
        or closing is None
        or closing.decided_by_id is None
    ):
        return ()
    if call.requester_id != reader.pk:
        return (
            gettext(
                "Refused by mistake? Ask %(who)s to have the agent make the call again."
            )
            % {"who": show_hidden(call.requester.get_username())},
        )
    advice = (gettext("Refused by mistake? Ask the agent to make the call again."),)
    if closing.reason_code == WRONG_VALUE:
        advice += (
            gettext("Tell the agent which value to correct: it does not know it."),
        )
    return advice


def _steps(
    line: str,
    decision: Step,
    tool: Step,
    result: Step,
    *,
    goes: str = "",
    sent: bool = False,
    arguments_kept: bool = True,
) -> CallSteps:
    """Return the state of a call; with no ``goes``, the state of one that never went.

    ``sent`` tells whether the arguments go, or went, to the tool.
    """
    return CallSteps(
        line=line,
        goes=goes or gettext("What did not go out"),
        goes_note=(
            gettext("chosen by the agent, sent as is")
            if sent
            else gettext("chosen by the agent")
        ),
        arguments_kept=arguments_kept,
        decision=decision,
        tool=tool,
        result=result,
    )


def _waiting(call: Call, approvals: ApprovalState | None) -> CallSteps:
    changed = call.compute_fingerprint() != call.fingerprint
    return _steps(
        str(call.get_status_display()),
        Step("person", NOW, "", pin=str(HERE)),
        Step(
            "tool",
            NEXT,
            gettext("The tool"),
            lines=(
                gettext("Nothing goes out without an approval.")
                if approvals is None
                else gettext("Nothing goes out without %(n)s approvals.")
                % {"n": approvals.needed},
            ),
        ),
        _result_to_come(),
        goes=(
            gettext("What the call holds")
            if changed
            else gettext("What goes out if the call is accepted")
        ),
        sent=not changed,
    )


def _expired(call: Call) -> CallSteps:
    return _steps(
        gettext("Expired, nothing went out"),
        Step(
            "clock",
            STOPPED,
            pgettext("call status", "Expired"),
            pin=str(STOPPED_HERE),
            lines=(
                gettext("Not accepted before %(date)s")
                % {"date": time_text(call.deadline)},
            ),
        ),
        _nothing_went_out(),
        _no_result(NEVER),
    )


def _agent_got(refusal: Decision, emptied: bool) -> str:
    """Return what the agent gets of the reason of a person.

    Before the codes existed, reststroke sent the text of the person.
    """
    if refusal.reason_code:
        return gettext("The agent gets only the reason.")
    return "" if emptied else gettext("The agent could read this text.")


def _refused_by_decision(call: Call, closing: Decision, reader: _Reader) -> CallSteps:
    emptied = call.content_emptied_at is not None
    by_person = closing.decided_by_id is not None
    return _steps(
        gettext("Refused, nothing went out"),
        Step(
            "person" if by_person else "rule",
            STOPPED,
            pgettext("call status", "Refused"),
            pin=str(STOPPED_HERE),
            lines=_decided_by(call, closing, reader),
            reason=person_reason(closing, emptied) if by_person else "",
            agent_got=_agent_got(closing, emptied) if by_person else "",
            advice=call_again_advice(call, closing, reader.user),
        ),
        _nothing_went_out(),
        _no_result(NEVER),
    )


def _refused_by_reststroke(call: Call, reader: _Reader) -> CallSteps:
    entry = refusal_entry(call)
    if entry is not None and entry.old_status == CallStatus.ACCEPTED:
        lines = (
            gettext("Refused by reststroke, %(date)s")
            % {"date": time_text(entry.created_at)},
            _refusal_reason(call),
        )
        return _never_went_out(call, _last_acceptance(call), reader, lines)
    if entry is None:
        lines = (gettext("by reststroke"),)
    else:
        moment = (
            gettext("by reststroke, while it waited, %(date)s")
            if entry.old_status == CallStatus.PENDING
            else gettext("by reststroke, on arrival, %(date)s")
        )
        lines = (moment % {"date": time_text(entry.created_at)}, _refusal_reason(call))
    return _steps(
        gettext("Refused, nothing went out"),
        Step(
            "gate",
            STOPPED,
            pgettext("call status", "Refused"),
            pin=str(STOPPED_HERE),
            lines=lines,
        ),
        _nothing_went_out(),
        _no_result(NEVER),
        arguments_kept=entry is None or entry.reason_code != ARGUMENTS_TOO_DEEP,
    )


def _accepted(call: Call, closing: Decision | None, reader: _Reader) -> CallSteps:
    if call.deadline_passed():
        late = gettext("The deadline passed before it went out.")
        return _never_went_out(call, closing, reader, (late,))
    by_rule = closing is not None and closing.decided_by_id is None
    # A person's acceptance waits for the agent to ask again. A rule accepts while the
    # agent asks, so a call that is still here is one whose agent went away.
    advice = (
        gettext(
            "It should have gone out at once. If it is still here in a minute, it will "
            "probably not go out any more."
        )
        if by_rule
        else gettext("The call waits for the agent to come and get the answer.")
    )
    return _steps(
        gettext("Accepted, not gone out yet"),
        _acceptance(call, closing, reader, NOW, pin=str(HERE), advice=(advice,)),
        Step("tool", NEXT, gettext("Not gone out yet")),
        _no_result(NEXT) if by_rule else _result_to_come(),
        goes=gettext("What goes out"),
        sent=True,
    )


def _never_went_out(
    call: Call,
    acceptance: Decision | None,
    reader: _Reader,
    lines: tuple[str, ...],
) -> CallSteps:
    """Return the state of a call that was accepted and stopped before the tool."""
    return _steps(
        gettext("Accepted, never went out"),
        _acceptance(call, acceptance, reader, DONE),
        Step(
            "tool",
            STOPPED,
            gettext("Never went out"),
            pin=str(STOPPED_HERE),
            broken=True,
            lines=lines,
        ),
        _no_result(NEVER),
    )


def _gone(call: Call, closing: Decision | None, reader: _Reader) -> CallSteps:
    """Return the state of a call that went to its tool.

    The two times come from the audit, which is the only place that holds them.
    """
    entries = [
        entry
        for entry in call.audit_entries.all()
        if entry.new_status == CallStatus.FORWARDED
    ]
    left = tuple(
        gettext("on %(date)s") % {"date": time_text(entry.created_at)}
        for entry in entries
        if entry.old_status == CallStatus.ACCEPTED
    )
    reported = tuple(
        gettext("reported %(date)s") % {"date": time_text(entry.created_at)}
        for entry in entries
        if entry.old_status == CallStatus.FORWARDED
    )
    tool_mark, tool_pin = DONE, ""
    if call.outcome == Call.Outcome.SUCCEEDED:
        line = gettext("Accepted, the tool succeeded")
        result = Step(
            "flag",
            DONE,
            result_title(call),
            pin=str(FINISHED),
            lines=reported,
        )
    elif call.outcome == Call.Outcome.FAILED:
        line = gettext("Accepted, the tool failed")
        result = Step(
            "cross",
            STOPPED,
            result_title(call),
            pin=str(STOPPED_HERE),
            lines=(
                *reported,
                gettext("Check in the tool what was done."),
                gettext("reststroke never sends a call again."),
            ),
        )
    elif call.outcome == Call.Outcome.UNKNOWN:
        line = gettext("Accepted, unknown result")
        tool_pin = str(LAST_KNOWN)
        result = Step(
            "question",
            NEXT,
            result_title(call),
            lines=(
                gettext("The tool may have acted."),
                gettext(
                    "Check in the tool before you ask the agent for this call again."
                )
                if reader.decides_nothing
                else gettext(
                    "Check in the tool before you accept a call that repeats this one."
                ),
            ),
        )
    else:
        line = gettext("Accepted, waiting for the result")
        tool_mark, tool_pin = NOW, str(HERE)
        result = Step("flag", NEXT, result_title(call))
    return _steps(
        line,
        _acceptance(call, closing, reader, DONE),
        Step("tool", tool_mark, gettext("Gone to the tool"), pin=tool_pin, lines=left),
        result,
        goes=gettext("What went out"),
        sent=True,
    )


def _acceptance(
    call: Call,
    decision: Decision | None,
    reader: _Reader,
    mark: str,
    *,
    pin: str = "",
    advice: tuple[str, ...] = (),
) -> Step:
    by_person = decision is not None and decision.decided_by_id is not None
    return Step(
        "person" if by_person else "rule",
        mark,
        pgettext("call status", "Accepted"),
        pin=pin,
        lines=_decided_by(call, decision, reader),
        advice=advice,
    )


def _decided_by(
    call: Call, decision: Decision | None, reader: _Reader
) -> tuple[str, ...]:
    """Return who made the decision and when: each person who accepted, or the rule."""
    if decision is None:
        return ()
    date = time_text(decision.decided_at)
    if decision.decided_by_id is not None:
        who = get_text_list(decider_names(call, decision, reader.user), gettext("and"))
        return (gettext("by %(who)s, %(date)s") % {"who": who, "date": date},)
    if reader.decides_nothing:
        who = decided_by_text(decision, reader.user, names_rule=False)
        return (gettext("by %(who)s, %(date)s") % {"who": who, "date": date},)
    if decision.rule_version is None:
        text = gettext("by rule %(rule)s, %(date)s")
    else:
        text = gettext("by rule %(rule)s, version %(version)s, %(date)s")
    return (
        text % {"rule": decision.rule, "version": decision.rule_version, "date": date},
    )


def _last_acceptance(call: Call) -> Decision | None:
    accepted = [
        decision
        for decision in call.decisions.all()
        if decision.outcome == Decision.Outcome.ACCEPTED
    ]
    return accepted[-1] if accepted else None


def _refusal_reason(call: Call) -> str:
    """Return why reststroke refused the call, as the gate got it, in a sentence."""
    code, _moment = refusals_of([call])[call.pk]
    emptied = call.content_emptied_at is not None
    return f"{page_reason(None, code, emptied, may_open=True)}."


def _nothing_went_out() -> Step:
    return Step("tool", NEVER, gettext("Nothing went out"))


def _no_result(mark: str) -> Step:
    return Step("flag", mark, gettext("No result"))


def _result_to_come() -> Step:
    return Step(
        "flag",
        NEXT,
        gettext("The result"),
        lines=(gettext("Shown here, if it is reported."),),
    )
