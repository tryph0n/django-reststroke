"""The fields of the log records of reststroke and of the gate.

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

    ARRIVAL_AGENT_KEY_UNKNOWN = "arrival_agent_key_unknown"
    ARRIVAL_AGENT_KEY_MISSING = "arrival_agent_key_missing"
    AGENT_CHECK_KEY_UNKNOWN = "agent_check_key_unknown"
    AGENT_CHECK_AGENT_DISABLED = "agent_check_agent_disabled"
    AGENT_CHECK_KEY_ENDED = "agent_check_key_ended"
    CALL_TRANSITION = "call_transition"
    REMINDER_PASS_FAILED = "reminder_pass_failed"
    TARGET_FUNCTION_FAILED = "target_function_failed"
    TARGET_VERSION_UNREADABLE = "target_version_unreadable"
    SIGN_IN_FUNCTION_FAILED = "sign_in_function_failed"
    TOOL_REPORT_REFUSED = "tool_report_refused"
    GATE_STARTING = "gate_starting"
    AGENT_KEY_MISSING = "agent_key_missing"
    AGENT_KEY_UNKNOWN = "agent_key_unknown"
    AGENT_KEY_AGENT_DISABLED = "agent_key_agent_disabled"
    AGENT_KEY_ENDED = "agent_key_ended"
    AGENT_KEY_NOT_CHECKED = "agent_key_not_checked"
    RESTSTROKE_NO_USABLE_ANSWER = "reststroke_no_usable_answer"
    UNKNOWN_REQUESTER = "unknown_requester"
    TOOL_REPORT_NOTICE_FAILED = "tool_report_notice_failed"
    OUTCOME_NOT_STORED = "outcome_not_stored"
    PLAIN_HTTP = "plain_http"
    HANDLE_NOT_MADE = "handle_not_made"
    FORWARD_FAILED = "forward_failed"
    REQUEST_UNREADABLE = "request_unreadable"
    TOOL_LIST_FAILED = "tool_list_failed"
    TOOL_SERVER_HELD_CLOSED = "tool_server_held_closed"
    REQUESTER_CHANGED = "requester_changed"
    CALL_CONTENT_UNUSABLE = "call_content_unusable"
    CALL_CONTENT_CHANGED = "call_content_changed"
    UNKNOWN_TOOL_SERVER = "unknown_tool_server"
    SIGNING_KEYS_FETCH_FAILED = "signing_keys_fetch_failed"
    TOKEN_EXP_NOT_FINITE = "token_exp_not_finite"
    TOKEN_CHECKS_FAILED = "token_checks_failed"
    TOKEN_CLAIMS_REFUSED = "token_claims_refused"
    GATE_NOT_ANSWERING = "gate_not_answering"
    CONNECTION_CLOSE_FAILED = "connection_close_failed"


# The kinds of event, each with the attribute names that its lines give
# (without the prefix). ``test_log_fields`` checks each line against this table
# and the page "Public API" against it.
EVENTS: dict[Event, tuple[str, ...]] = {
    Event.ARRIVAL_AGENT_KEY_UNKNOWN: (),
    Event.ARRIVAL_AGENT_KEY_MISSING: (),
    Event.AGENT_CHECK_KEY_UNKNOWN: (),
    Event.AGENT_CHECK_AGENT_DISABLED: ("agent",),
    Event.AGENT_CHECK_KEY_ENDED: ("agent",),
    Event.CALL_TRANSITION: (
        "call_id",
        "stable_id",
        "old_status",
        "new_status",
        "reason_code",
        "actor_id",
        "rule_id",
        "rule_version",
    ),
    Event.REMINDER_PASS_FAILED: ("error_type",),
    Event.TARGET_FUNCTION_FAILED: (
        "call_id",
        "stable_id",
        "tool",
        "error_type",
        "reason_code",
    ),
    Event.TARGET_VERSION_UNREADABLE: (
        "call_id",
        "stable_id",
        "tool",
        "error_type",
        "reason_code",
    ),
    Event.SIGN_IN_FUNCTION_FAILED: ("error_type", "reason_code"),
    Event.TOOL_REPORT_REFUSED: ("server", "reason_code"),
    Event.GATE_STARTING: ("host", "port", "mode"),
    Event.AGENT_KEY_MISSING: (),
    Event.AGENT_KEY_UNKNOWN: (),
    Event.AGENT_KEY_AGENT_DISABLED: (),
    Event.AGENT_KEY_ENDED: (),
    Event.AGENT_KEY_NOT_CHECKED: (),
    Event.RESTSTROKE_NO_USABLE_ANSWER: (
        "call_id",
        "http_status",
        "reason_code",
        "error_type",
    ),
    Event.UNKNOWN_REQUESTER: (),
    Event.TOOL_REPORT_NOTICE_FAILED: ("server", "http_status", "error_type"),
    Event.OUTCOME_NOT_STORED: ("call_id", "stable_id", "http_status", "error_type"),
    Event.PLAIN_HTTP: ("config_field",),
    Event.HANDLE_NOT_MADE: ("call_id", "reason_code"),
    Event.FORWARD_FAILED: ("call_id", "stable_id", "server", "error_type"),
    Event.REQUEST_UNREADABLE: (),
    Event.TOOL_LIST_FAILED: ("server", "mcp_revision"),
    Event.TOOL_SERVER_HELD_CLOSED: ("server", "error_type", "reason_code"),
    Event.REQUESTER_CHANGED: ("call_id", "stable_id", "reason_code"),
    Event.CALL_CONTENT_UNUSABLE: ("call_id", "reason_code"),
    Event.CALL_CONTENT_CHANGED: ("call_id", "reason_code"),
    Event.UNKNOWN_TOOL_SERVER: ("call_id", "reason_code"),
    Event.SIGNING_KEYS_FETCH_FAILED: ("error_type",),
    Event.TOKEN_EXP_NOT_FINITE: (),
    Event.TOKEN_CHECKS_FAILED: ("error_type",),
    Event.TOKEN_CLAIMS_REFUSED: ("reason_code",),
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
