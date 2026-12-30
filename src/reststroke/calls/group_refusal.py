"""The refusal of several calls with one click, each call with its own decision.

Only a refusal has this path. An acceptance lets a call out, so a person reads the
call on its page and accepts it alone.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from django.contrib.auth.models import AbstractUser
from django.http import HttpRequest

from reststroke.calls.decisions import (
    ALREADY_DECIDED,
    FINGERPRINT_MISMATCH,
    DecisionRefused,
    decide,
)
from reststroke.models import Call, Decision
from reststroke.sign_in_ways import SIGN_IN_WAY_NOT_ALLOWED

# Nobody reads more calls than that again on one page. It is also far below the number
# of fields that Django accepts in a form (DATA_UPLOAD_MAX_NUMBER_FIELDS).
MOST_CALLS = 100


@dataclass
class GroupResult:
    """What a refusal of several calls did, by the numbers of the calls.

    Attributes:
        refused: The calls that this click refused.
        closed: The calls that waited no more when the click came.
        changed: The calls whose content is not the one that the person read. They
            still wait.
        withheld: The calls that do not exist and the calls that the person may not
            decide, together: to tell them apart would tell that a call exists.
        sign_in_barred: Whether ``decide()`` refused the sign-in way of the person.
    """

    refused: list[int] = field(default_factory=list)
    closed: list[int] = field(default_factory=list)
    changed: list[int] = field(default_factory=list)
    withheld: list[int] = field(default_factory=list)
    sign_in_barred: bool = False

    @property
    def total(self) -> int:
        """The number of different calls that the person sent."""
        return sum(
            len(calls)
            for calls in (self.refused, self.closed, self.changed, self.withheld)
        )


def refuse_calls(
    fingerprints: Mapping[int, str],
    user: AbstractUser,
    reason_code: str,
    details: str,
    request: HttpRequest,
) -> GroupResult:
    """Refuse each call through ``decide()``, in the order of the numbers.

    Each call has its own transaction, so the caller must run outside any
    transaction: with ``ATOMIC_REQUESTS``, its view needs
    ``transaction.non_atomic_requests``. Else an error on one call undoes the refusals
    before it, and the request holds the locks of all the calls to its end. A call that
    ``decide()`` does not refuse stops none of the others. Any other error stops the
    group: the calls already refused stay refused, because their agents may already
    have the answer, and the others still wait.

    Args:
        fingerprints: The fingerprint of each call as the page showed it, by number.
        user: The person who refuses.
        reason_code: The code of the reason, one of ``PERSON_REASONS``.
        details: The details that the person wrote, the same for each call. The
            caller checks before that the reason has the details that it needs.
        request: The request of the person.
    """
    result = GroupResult()
    for number in sorted(fingerprints):
        try:
            decide(
                Call(pk=number),
                user,
                Decision.Outcome.REFUSED,
                details,
                reason_code=reason_code,
                fingerprint=fingerprints[number],
                request=request,
            )
        except Call.DoesNotExist:
            result.withheld.append(number)
        except DecisionRefused as refused:
            if refused.reason_code == ALREADY_DECIDED:
                result.closed.append(number)
            elif refused.reason_code == FINGERPRINT_MISMATCH:
                result.changed.append(number)
            else:
                result.withheld.append(number)
                if refused.reason_code == SIGN_IN_WAY_NOT_ALLOWED:
                    result.sign_in_barred = True
        else:
            result.refused.append(number)
    return result
