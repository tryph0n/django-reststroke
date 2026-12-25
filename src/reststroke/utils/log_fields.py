"""The fields of the log records of reststroke and of the gate (#347).

Each log line of reststroke and of the gate names its kind of event with a
short code and gives each value of its text as an attribute of its log record,
so a log tool can filter and alert on fields instead of on text. A line passes
``extra=log_fields(Event.X, name=value, ...)`` to the logger.

Every attribute name has the prefix ``reststroke_``: the log record has
attributes of its own (``name``, ``module``, ``process``) and a clash makes the
log call raise ``KeyError`` in the request that logs. No value is an argument,
a text of the agent, a key, a token or a text of a tool server: only
identifiers, short codes, names of the configuration and types of errors.

This module imports no Django, so the gate can import it.
"""

from enum import StrEnum

PREFIX = "reststroke_"


class Event(StrEnum):
    """The kinds of event; the value is the code that the record carries."""

    ARRIVAL_NO_AGENT = "arrival_no_agent"
    ARRIVAL_NO_AGENT_KEY = "arrival_no_agent_key"
    AGENT_CHECK_NO_AGENT = "agent_check_no_agent"
    AGENT_CHECK_DISABLED = "agent_check_disabled"
    AGENT_CHECK_KEY_ENDED = "agent_check_key_ended"
    CALL_TRANSITION = "call_transition"
    REMINDER_PASS_FAILED = "reminder_pass_failed"
    TARGET_FUNCTION_FAILED = "target_function_failed"
    TARGET_VERSION_UNREADABLE = "target_version_unreadable"
    SIGN_IN_CHECK_FAILED = "sign_in_check_failed"
    TOOL_REPORT_REFUSED = "tool_report_refused"
    GATE_STARTING = "gate_starting"
    KEY_MISSING = "key_missing"
    KEY_REFUSED = "key_refused"
    KEY_AGENT_DISABLED = "key_agent_disabled"
    KEY_ENDED = "key_ended"
    KEY_NO_ANSWER = "key_no_answer"
    NO_USABLE_ANSWER = "no_usable_answer"
    UNKNOWN_REQUESTER = "unknown_requester"
    TOOL_REPORT_NOTICE_FAILED = "tool_report_notice_failed"
    OUTCOME_NOT_STORED = "outcome_not_stored"
    PLAIN_HTTP = "plain_http"
    NO_HANDLE = "no_handle"
    FORWARD_FAILED = "forward_failed"
    ENTRANCE_UNREADABLE = "entrance_unreadable"
    TOOL_LIST_FAILED = "tool_list_failed"
    TOOL_SERVER_CLOSED = "tool_server_closed"
    REQUESTER_CHANGED = "requester_changed"
    CONTENT_UNUSABLE = "content_unusable"
    CALL_CHANGED = "call_changed"
    UNKNOWN_TOOL_SERVER = "unknown_tool_server"
    KEYS_FETCH_FAILED = "keys_fetch_failed"
    TOKEN_EXP_NOT_FINITE = "token_exp_not_finite"
    TOKEN_CHECKS_FAILED = "token_checks_failed"
    TOKEN_REFUSED = "token_refused"
    GATE_NOT_ANSWERING = "gate_not_answering"
    CONNECTION_CLOSE_FAILED = "connection_close_failed"


# The kinds of event, each with the attribute names that its lines give
# (without the prefix). ``test_log_fields`` checks each line against this table
# and the page "Public API" against it.
EVENTS: dict[Event, tuple[str, ...]] = {
    Event.ARRIVAL_NO_AGENT: (),
    Event.ARRIVAL_NO_AGENT_KEY: (),
    Event.AGENT_CHECK_NO_AGENT: (),
    Event.AGENT_CHECK_DISABLED: ("agent",),
    Event.AGENT_CHECK_KEY_ENDED: ("agent",),
    Event.CALL_TRANSITION: (
        "call_id",
        "stable_id",
        "old_status",
        "new_status",
        "code",
        "actor_id",
        "rule",
        "rule_version",
    ),
    Event.REMINDER_PASS_FAILED: ("error_type",),
    Event.TARGET_FUNCTION_FAILED: (
        "call_id",
        "stable_id",
        "tool",
        "error_type",
        "code",
    ),
    Event.TARGET_VERSION_UNREADABLE: (
        "call_id",
        "stable_id",
        "tool",
        "error_type",
        "code",
    ),
    Event.SIGN_IN_CHECK_FAILED: ("error_type", "code"),
    Event.TOOL_REPORT_REFUSED: ("server", "code"),
    Event.GATE_STARTING: ("host", "port", "mode"),
    Event.KEY_MISSING: (),
    Event.KEY_REFUSED: (),
    Event.KEY_AGENT_DISABLED: (),
    Event.KEY_ENDED: (),
    Event.KEY_NO_ANSWER: (),
    Event.NO_USABLE_ANSWER: ("call_id", "http_status", "code", "error_type"),
    Event.UNKNOWN_REQUESTER: ("call_id",),
    Event.TOOL_REPORT_NOTICE_FAILED: ("server", "http_status", "error_type"),
    Event.OUTCOME_NOT_STORED: ("call_id", "stable_id", "http_status", "error_type"),
    Event.PLAIN_HTTP: ("field",),
    Event.NO_HANDLE: ("call_id", "code"),
    Event.FORWARD_FAILED: ("call_id", "stable_id", "server", "error_type"),
    Event.ENTRANCE_UNREADABLE: (),
    Event.TOOL_LIST_FAILED: ("server", "revision"),
    Event.TOOL_SERVER_CLOSED: ("server", "error_type", "code"),
    Event.REQUESTER_CHANGED: ("call_id", "stable_id", "code"),
    Event.CONTENT_UNUSABLE: ("call_id", "code"),
    Event.CALL_CHANGED: ("call_id", "code"),
    Event.UNKNOWN_TOOL_SERVER: ("call_id", "code"),
    Event.KEYS_FETCH_FAILED: ("error_type",),
    Event.TOKEN_EXP_NOT_FINITE: (),
    Event.TOKEN_CHECKS_FAILED: ("error_type",),
    Event.TOKEN_REFUSED: ("reason",),
    Event.GATE_NOT_ANSWERING: ("error_type",),
    Event.CONNECTION_CLOSE_FAILED: ("error_type",),
}


def log_fields(event: Event, **values: object) -> dict[str, object]:
    """Return the ``extra`` of a log call: the code of the event and its values.

    Args:
        event: The kind of event.
        **values: The attributes of the line, by name without the prefix. A
            value of ``None`` is left out, so a line gives only what its
            process has.

    Returns:
        A dictionary whose each key has the prefix ``reststroke_``.
    """
    fields: dict[str, object] = {PREFIX + "event": str(event)}
    fields.update(
        {PREFIX + name: value for name, value in values.items() if value is not None}
    )
    return fields
