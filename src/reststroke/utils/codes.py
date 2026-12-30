"""The short codes that a gate and reststroke exchange."""

import re

# A code that a log line may hold as it is: 1 to 64 ASCII letters, digits or
# "_", so it carries no text of a tool server. Match it with ``fullmatch``.
SHORT_CODE = re.compile(r"[A-Za-z0-9_]{1,64}")

# The codes below are read by the gate and by reststroke: this module imports no
# Django, so the gate can import them.

# No agent has the key that the call carries. The gate reads a 403 with
# this error as an unknown key.
UNKNOWN_AGENT = "unknown_agent"
# The agent of the call is disabled. Its call is refused before the rules.
# The gate reads it as the answer "no" with this reason, and sends it
# in its own 403 for a disabled key.
AGENT_DISABLED = "agent_disabled"
# The key of the agent ended: its end date is past. Its call is refused
# at entry, and its open calls at their forward, as for a disabled agent. The
# gate reads it as the answer "no" with this reason.
AGENT_KEY_ENDED = "agent_key_ended"
# The error of the arrival for a requester that no user has (ADR-004). The gate
# gives "no" with ``NOT_ALLOWED`` for it, so a stolen agent key cannot show
# which user names exist.
UNKNOWN_REQUESTER = "unknown_requester"
# The code that the gate gets in place of a code about a person whom the list of
# the agent does not name. It is never stored: it has no audit entry, and its
# label is only in ``page_reason()``, for the pages that show what the gate got.
NOT_ALLOWED = "not_allowed"
# The deadline of the call has passed: it cannot be accepted any more, and its
# expiry gives this code to the gate. The refusal at the deadline is a
# default event of a person with no stored choice.
DEADLINE_PASSED = "deadline_passed"
