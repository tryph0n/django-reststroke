"""The HTTP interface that a gate calls (ADR-004)."""

from typing import NamedTuple

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from reststroke.arrivals import ArrivalError, receive_call
from reststroke.statuses import CallStatus
from reststroke.utils import strict_json

# The body is not a JSON object, or it holds a number that JSON does not allow.
INVALID_JSON = "invalid_json"
# A key is absent, has the wrong type, is empty or is too long.
INVALID_FIELD = "invalid_field"
# The content type is not application/json.
UNSUPPORTED_MEDIA_TYPE = "unsupported_media_type"

# The statuses of a call that have an answer. #148 and #129 add the others.
ANSWER_OF_STATUS = {CallStatus.PENDING: "pending"}

_MAX_REFERENCE = 255


class _Key(NamedTuple):
    name: str
    kind: type
    required: bool
    default: object
    max_length: int | None


# The keys of the request, in the order in which they are checked (ADR-004).
_KEYS = (
    _Key("agent", str, True, None, None),
    _Key("requester", str, True, None, None),
    _Key("server", str, True, None, None),
    _Key("tool", str, True, None, None),
    _Key("arguments", dict, False, None, None),
    _Key("requester_message", str, False, "", None),
    _Key("justification", str, False, "", None),
    _Key("evidence", str, False, "", None),
    _Key("session_reference", str, True, None, _MAX_REFERENCE),
    _Key("origin_reference", str, True, None, _MAX_REFERENCE),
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


def _error(code: str, status: int, **extra: str) -> JsonResponse:
    return JsonResponse({"error": code, **extra}, status=status)


@csrf_exempt
@require_POST
def arrival(request: HttpRequest) -> JsonResponse:
    """Store the call of a gate as pending and answer at once (ADR-004)."""
    if request.content_type != "application/json":
        return _error(UNSUPPORTED_MEDIA_TYPE, 415)
    try:
        body = strict_json.loads(request.body)
    except ValueError:
        return _error(INVALID_JSON, 400)
    if not isinstance(body, dict):
        return _error(INVALID_JSON, 400)
    try:
        arguments = _arrival_arguments(body)
    except _InvalidField as invalid:
        return _error(INVALID_FIELD, 400, field=invalid.field)
    try:
        call = receive_call(**arguments)
    except ArrivalError as refused:
        return _error(refused.code, 400)
    return JsonResponse(
        {"call": str(call.pk), "answer": ANSWER_OF_STATUS[call.status]}, status=201
    )
