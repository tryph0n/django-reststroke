"""The HTTP interface that a gate calls (ADR-004)."""

import logging
from collections.abc import Callable
from datetime import UTC
from functools import wraps
from hmac import compare_digest
from typing import NamedTuple

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_GET, require_POST

from reststroke.calls.arrivals import (
    INVALID_CHARACTER,
    UNKNOWN_TOOL,
    ArrivalError,
    find_agent,
    public_reason,
    receive_call,
    refusal_of,
)
from reststroke.calls.forwards import forward_call
from reststroke.calls.outcomes import REPORTED_OUTCOMES, report_outcome
from reststroke.models import Call
from reststroke.signals import send_request_refused
from reststroke.statuses import CallStatus
from reststroke.tools.definitions import forget_definitions, store_definitions
from reststroke.utils import strict_json
from reststroke.utils.codes import (
    AGENT_DISABLED,
    AGENT_KEY_ENDED,
    SHORT_CODE,
    UNKNOWN_AGENT,
    UNKNOWN_REQUESTER,
)
from reststroke.utils.days import day_of, has_ended
from reststroke.utils.depth import is_too_deep
from reststroke.utils.keys import key_hash
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)
from reststroke.utils.text import has_unstorable

logger = logging.getLogger(__name__)

# The request does not carry the key of a known gate (#189).
UNKNOWN_GATE = "unknown_gate"
# The body is not a JSON object, or it holds a number that JSON does not allow.
INVALID_JSON = "invalid_json"
# A key is absent, has the wrong type, is empty or is too long.
INVALID_FIELD = "invalid_field"
# The content type is not application/json.
UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"
# No call has this identifier.
UNKNOWN_CALL = "unknown_call"
# The call takes no report: it is not forwarded, it has an outcome, or the
# delay after its forward has passed. One code for the three (#185).
OUTCOME_NOT_OPEN = "outcome_not_open"

# The answer of each status of a call (ADR-004). A forwarded call is not sent
# again, so it answers "no". An expired call will not pass, so it answers "no"
# (#183).
ANSWER_OF_STATUS = {
    CallStatus.PENDING: "pending",
    CallStatus.ACCEPTED: "yes",
    CallStatus.REFUSED: "no",
    CallStatus.FORWARDED: "no",
    CallStatus.EXPIRED: "no",
}

_MAX_REFERENCE = 255


class _Key(NamedTuple):
    name: str
    kind: type
    required: bool
    default: object
    max_length: int | None


# The keys of the request, in the order in which they are checked (ADR-004).
_KEYS = (
    _Key("agent_key", str, True, None, None),
    _Key("requester", str, True, None, None),
    _Key("server", str, True, None, _MAX_REFERENCE),
    _Key("tool", str, True, None, _MAX_REFERENCE),
    _Key("arguments", dict, False, None, None),
    _Key("requester_message", str, False, "", None),
    _Key("justification", str, False, "", None),
    _Key("evidence", str, False, "", None),
    _Key("session_reference", str, True, None, _MAX_REFERENCE),
    _Key("origin_reference", str, True, None, _MAX_REFERENCE),
    _Key("requester_proven", bool, False, False, None),
)


class _InvalidField(Exception):
    def __init__(self, field: str) -> None:
        self.field = field
        super().__init__(field)


def _arrival_arguments(body: dict[str, object]) -> dict[str, object]:
    """Return the keyword arguments of ``receive_call()``, or raise ``_InvalidField``."""
    result = {}
    for key in _KEYS:
        if key.name not in body:
            if key.required:
                raise _InvalidField(key.name)
            result[key.name] = key.default
            continue
        value = body[key.name]
        if not isinstance(value, key.kind):
            raise _InvalidField(key.name)
        if key.kind is str and key.required and not value:
            raise _InvalidField(key.name)
        if key.max_length is not None and len(value) > key.max_length:
            raise _InvalidField(key.name)
        result[key.name] = value
    return result


def _served_definitions(value: object) -> dict[str, dict[str, object]] | None:
    """Return the definition of each served tool by its name, or None if invalid.

    Each served tool is an object with a ``name`` that no other tool of the
    list has; its definition is the object without the name.
    """
    if not isinstance(value, list) or is_too_deep(value):
        return None
    definitions = {}
    for served in value:
        if not isinstance(served, dict):
            return None
        name = served.get("name")
        if not isinstance(name, str) or not name or name in definitions:
            return None
        definitions[name] = {key: item for key, item in served.items() if key != "name"}
    return definitions


def _answer_body(call: Call) -> dict[str, str]:
    """Return the answer of the call.

    With "no", it holds the reason of the person or the rule that refused, and
    no other fact of the decision (ADR-003). A call refused at entry or before
    the gate forwards it (#184) has no refused decision: its reason is the code
    of the audit entry that made it refused, with the target codes shown as one
    (``public_reason()``). A code about a named person stays as it is while the
    list of the agent names that person, and is ``not_allowed`` when it does
    not; the list is read at each answer (``refusal_of()``, #510). An expired
    call has no decision either: its reason is the code of the audit entry of
    its expiry (#183). The reason of a forwarded call is empty.

    With "pending", it holds the deadline of the call, in ISO 8601 UTC, so that
    the gate drops its handle at the deadline (#186).
    """
    body = {"call": str(call.pk), "answer": ANSWER_OF_STATUS[call.status]}
    if call.status == CallStatus.PENDING:
        body["deadline"] = call.deadline.astimezone(UTC).isoformat()
    elif call.status == CallStatus.REFUSED:
        body["reason"] = refusal_of(call)[0]
    elif call.status == CallStatus.EXPIRED:
        entry = call.audit_entries.filter(
            old_status=CallStatus.PENDING, new_status=CallStatus.EXPIRED
        ).first()
        body["reason"] = public_reason(entry.reason_code, call.tool)
    elif call.status == CallStatus.FORWARDED:
        body["reason"] = ""
    return body


# The HTTP status of each error code (RFC 9110, section 15.5; ADR-004). A code
# that the gate reads gets one status on each route that gives it. 422: the
# syntax is right and reststroke cannot process what the request holds. 403,
# not 401, for an unknown agent key: 401 stays the answer to a wrong key of the
# gate, so a gate tells its own key from the key of an agent (#504).
STATUS_OF_ERROR = {
    UNKNOWN_GATE: 401,
    UNSUPPORTED_MEDIA_TYPE: 415,
    INVALID_JSON: 400,
    INVALID_FIELD: 422,
    INVALID_CHARACTER: 422,
    UNKNOWN_AGENT: 403,
    UNKNOWN_REQUESTER: 422,
    UNKNOWN_TOOL: 422,
    UNKNOWN_CALL: 404,
    OUTCOME_NOT_OPEN: 409,
}


def _error(code: str, **extra: str) -> JsonResponse:
    return JsonResponse({"error": code, **extra}, status=STATUS_OF_ERROR[code])


def _refused_request(code: str, **extra: str) -> JsonResponse:
    """Answer an error of the arrival, and send ``request_refused`` for it (#502).

    The signal gives the code and, for ``invalid_field``, the name of the key,
    as the answer does.
    """
    send_request_refused(code, extra.get("field", ""))
    return _error(code, **extra)


def _known_gate(request: HttpRequest) -> bool:
    """Return whether the request carries ``Authorization: Bearer`` and a known key.

    reststroke keeps only the hash of each key (``RESTSTROKE_GATE_KEY_HASHES``),
    so it compares the hash of the key that the request carries. It never
    raises: a setting or an item of a wrong type means no known gate. An
    exception here would put the key in an error report, as a local variable.
    """
    scheme, _, key = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not key:
        return False
    sent = key_hash(key)
    known = getattr(settings, "RESTSTROKE_GATE_KEY_HASHES", ())
    if not isinstance(known, list | tuple | set | frozenset):
        return False
    return any(
        compare_digest(sent, digest)
        for digest in known
        if isinstance(digest, str) and digest.isascii()
    )


def gate_only(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
    """Answer ``unknown_gate`` (401) to a request without the key of a known gate.

    The check runs before the view, so before its method, media type, JSON and
    lookups: such a request changes nothing and the answer is the same for any
    route, method and body (#189). ``reststroke.urls`` applies it to each route.
    The route is exempt from the CSRF check: the key, not a cookie, identifies
    the gate, and a browser does not send it by itself (ADR-004).
    """

    @wraps(view)
    def checked(request: HttpRequest, *args: object, **kwargs: object) -> HttpResponse:
        if not _known_gate(request):
            response = _error(UNKNOWN_GATE)
            response["WWW-Authenticate"] = 'Bearer realm="reststroke"'
            return response
        return view(request, *args, **kwargs)

    return csrf_exempt(checked)


@require_POST
@sensitive_variables()
def arrival(request: HttpRequest) -> JsonResponse:
    """Store the call of a gate and answer at once (ADR-004).

    The body holds the agent key, so an error report shows no local variable
    of this view or of the functions that it calls (#190).
    """
    if request.content_type != "application/json":
        return _refused_request(UNSUPPORTED_MEDIA_TYPE)
    try:
        body = strict_json.loads(request.body)
    except ValueError:
        return _refused_request(INVALID_JSON)
    if not isinstance(body, dict):
        return _refused_request(INVALID_JSON)
    try:
        arguments = _arrival_arguments(body)
    except _InvalidField as invalid:
        if invalid.field == "agent_key":
            logger.warning(
                "arrival refused: the call has no agent key",
                extra=log_fields(Event.ARRIVAL_NO_AGENT_KEY),
            )
        return _refused_request(INVALID_FIELD, field=invalid.field)
    try:
        call = receive_call(**arguments)
    except ArrivalError as refused:
        return _refused_request(refused.code)
    return JsonResponse(_answer_body(call), status=201)


@require_POST
@sensitive_variables()
def agent_check(request: HttpRequest) -> JsonResponse:
    """Tell the gate whether the key of an agent is the key of an active agent.

    A disabled agent gets ``agent_disabled``, and an active agent whose key is
    past its end date (the day of the check, in ``TIME_ZONE``) gets
    ``agent_key_ended`` (#591).

    The gate asks it on each HTTP request of an agent (#355). The body holds
    the agent key, so an error report shows no local variable of this view
    (#190). It stores no call, no session and no audit entry, and an active
    key writes no log line. A refused key writes one WARNING line that never
    holds the key. The flag and the end date are read with no lock: a check at
    the moment of the disable, or of the move of the end date to an earlier
    day, can still answer "yes", and the next tool call is refused at arrival.
    """
    if request.content_type != "application/json":
        return _error(UNSUPPORTED_MEDIA_TYPE)
    try:
        body = strict_json.loads(request.body)
    except ValueError:
        return _error(INVALID_JSON)
    if not isinstance(body, dict):
        return _error(INVALID_JSON)
    key = body.get("agent_key")
    if not isinstance(key, str) or not key:
        return _error(INVALID_FIELD, field="agent_key")
    agent = find_agent(key)
    if agent is None:
        logger.warning(
            "agent check refused: no agent has the key",
            extra=log_fields(Event.AGENT_CHECK_NO_AGENT),
        )
        return _error(UNKNOWN_AGENT)
    if not agent.is_active:
        logger.warning(
            "agent check refused: the agent %r is disabled",
            agent.name,
            extra=log_fields(Event.AGENT_CHECK_DISABLED, agent=agent.name),
        )
        return JsonResponse({"answer": "no", "reason": AGENT_DISABLED})
    if has_ended(agent.key_end_date, day_of(timezone.now())):
        logger.warning(
            "agent check refused: the key of the agent %r has ended",
            agent.name,
            extra=log_fields(Event.AGENT_CHECK_KEY_ENDED, agent=agent.name),
        )
        return JsonResponse({"answer": "no", "reason": AGENT_KEY_ENDED})
    return JsonResponse({"answer": "yes"})


@never_cache
@require_GET
def answer(request: HttpRequest, call_id: str) -> JsonResponse:
    """Give the gate the answer of a call (ADR-004).

    The answer of an accepted call also gives the content stored at the arrival
    (``server``, ``tool``, ``arguments``) and the user name of the requester, so
    that a gate that keeps no waiting call checks them before it asks for the
    forward (#529). The forward and the other statuses give none of them.
    """
    try:
        call = Call.objects.select_related("requester").get(pk=call_id)
    except (Call.DoesNotExist, ValueError):
        return _error(UNKNOWN_CALL)
    body: dict[str, object] = dict(_answer_body(call))
    if call.status == CallStatus.ACCEPTED:
        body["server"] = call.server_name
        body["tool"] = call.tool_name
        body["arguments"] = call.arguments
        body["requester"] = call.requester.get_username()
    return JsonResponse(body)


@never_cache
@require_POST
def forward(request: HttpRequest, call_id: str) -> JsonResponse:
    """Forward an accepted call that did not change, and give the answer (ADR-004).

    "yes" only for the request that forwards the call; a later request gets the
    answer of the status. This "yes" also gives the requester that reststroke
    recorded, for the read tool that the gate calls, and the stable identifier of
    the call, for the tool that runs it.
    """
    if request.content_type != "application/json":
        return _error(UNSUPPORTED_MEDIA_TYPE)
    try:
        call, forwarded = forward_call(call_id)
    except (Call.DoesNotExist, ValueError):
        return _error(UNKNOWN_CALL)
    if forwarded:
        return JsonResponse(
            {
                "call": str(call.pk),
                "answer": "yes",
                "requester": call.requester.get_username(),
                "stable_id": str(call.stable_id),
            }
        )
    return JsonResponse(_answer_body(call))


@never_cache
@require_POST
def outcome(request: HttpRequest, call_id: str) -> JsonResponse:
    """Store the outcome that the gate reports for a call that it forwarded (ADR-004).

    The answer gives back only the identifier and the reported outcome, and a
    refused report gets one code whatever the cause, so the route tells no
    other fact of the call.
    """
    if request.content_type != "application/json":
        return _error(UNSUPPORTED_MEDIA_TYPE)
    try:
        body = strict_json.loads(request.body)
    except ValueError:
        return _error(INVALID_JSON)
    if not isinstance(body, dict):
        return _error(INVALID_JSON)
    reported = body.get("outcome")
    if not isinstance(reported, str) or reported not in REPORTED_OUTCOMES:
        return _error(INVALID_FIELD, field="outcome")
    try:
        call, stored = report_outcome(call_id, reported)
    except (Call.DoesNotExist, ValueError):
        return _error(UNKNOWN_CALL)
    if not stored:
        return _error(OUTCOME_NOT_OPEN)
    return JsonResponse({"call": str(call.pk), "outcome": reported})


def _server_body(request: HttpRequest) -> tuple[dict[str, object], str] | JsonResponse:
    """Return the body of a tool route and its server, or the answer to an error.

    The two tool routes check in this order: the media type, a JSON object,
    then ``server``, a non-empty string.
    """
    if request.content_type != "application/json":
        return _error(UNSUPPORTED_MEDIA_TYPE)
    try:
        body = strict_json.loads(request.body)
    except ValueError:
        return _error(INVALID_JSON)
    if not isinstance(body, dict):
        return _error(INVALID_JSON)
    server = body.get("server")
    if not isinstance(server, str) or not server:
        return _error(INVALID_FIELD, field="server")
    return body, server


def _refused_report(server: str, code: str, **extra: str) -> JsonResponse:
    """Forget the tools of the server, then answer the refusal of its report.

    A server with U+0000 or a surrogate code point forgets nothing: PostgreSQL
    refuses such a text as a query parameter, and no tool can have it.
    """
    if not has_unstorable(server):
        forget_definitions(server, code)
    return _error(code, **extra)


@never_cache
@require_POST
def tools(request: HttpRequest) -> JsonResponse:
    """Store the tools that a tool server serves, as the gate reports them (#187).

    The gate reports them on each ``tools/list``. A new definition makes its
    tool to review, and a served tool that reststroke does not know is left out
    (``store_definitions()``). A report refused once its server is read, on
    ``tools`` or on a character, forgets the definitions of the tools of that
    server (``forget_definitions()``, #291); its answer does not change. The
    answer is empty, so the route tells nothing of the tools that reststroke
    knows.
    """
    checked = _server_body(request)
    if isinstance(checked, JsonResponse):
        return checked
    body, server = checked
    definitions = _served_definitions(body.get("tools"))
    if definitions is None:
        return _refused_report(server, INVALID_FIELD, field="tools")
    if has_unstorable(server) or has_unstorable(definitions):
        return _refused_report(server, INVALID_CHARACTER)
    store_definitions(server, definitions)
    return JsonResponse({})


@never_cache
@require_POST
def tools_refused(request: HttpRequest) -> JsonResponse:
    """Forget the tools of a server whose report reststroke refused (#291).

    The gate sends this notice after a refused report, because a refusal before
    reststroke reads the server (the media type, the JSON, a body over the
    limit of Django) forgets nothing in ``tools()``. ``code`` is the code of
    the refusal, a short code, so the log holds no text of the tool server.
    A second notice forgets and logs again. The answer is empty.
    """
    checked = _server_body(request)
    if isinstance(checked, JsonResponse):
        return checked
    body, server = checked
    code = body.get("code")
    if not isinstance(code, str) or SHORT_CODE.fullmatch(code) is None:
        return _error(INVALID_FIELD, field="code")
    if has_unstorable(server):
        return _error(INVALID_CHARACTER)
    forget_definitions(server, code)
    return JsonResponse({})
