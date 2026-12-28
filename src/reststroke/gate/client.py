"""The client of the gate for the routes of ADR-004."""

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import quote

import httpx2

from reststroke.gate.config import GateConfig
from reststroke.utils.codes import (
    AGENT_DISABLED,
    AGENT_KEY_ENDED,
    NOT_ALLOWED,
    SHORT_CODE,
    UNKNOWN_AGENT,
    UNKNOWN_REQUESTER,
)
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)

logger = logging.getLogger(__name__)

# The code of a refusal that comes from the gate, not from a person or a rule.
NO_ANSWER = "no_answer"

ANSWERS = ("yes", "no", "pending")

# The agent gets the same answer for an unknown requester and for a requester
# that the list of the agent does not name, so a stolen agent key cannot
# show which user names exist.
# reststroke answers 422; the gate also reads 400, because during an update the
# gate and reststroke can run two versions and an unknown name must still look
# like a name outside the list.
UNKNOWN_REQUESTER_STATUSES = frozenset({400, 422})

# The outcomes that the gate reports after the tool answers. A tool
# error is "failed".
SUCCEEDED = "succeeded"
FAILED = "failed"

UNSHOWN_CODE = "unshown"


@dataclass(frozen=True)
class Content:
    """The content of an accepted call, as the later answer gives it.

    ``arguments`` is parsed with JSON floats, as the gate parses what the agent
    sends, so that the digest of the handle compares the same forms.
    """

    server: str
    tool: str
    arguments: dict[str, object]
    requester: str


@dataclass(frozen=True)
class Answer:
    """What reststroke answered, or a refusal when it gave no usable answer.

    A "pending" answer always has its ``deadline``, an aware datetime in UTC.
    The later answer "yes" has its ``content`` when reststroke gives a usable
    one, else None (``ask_answer`` only).
    """

    answer: str
    call: str = ""
    reason: str = ""
    error: str = ""
    requester: str = ""
    stable_id: str = ""
    deadline: datetime | None = None
    content: Content | None = None


def _read_deadline(value: object) -> datetime | None:
    """Return the deadline of a "pending" answer in UTC, or None if it is not usable.

    The value must be an ISO 8601 string with a UTC offset: a naive time does
    not say which instant it is.
    """
    if not isinstance(value, str):
        return None
    try:
        deadline = datetime.fromisoformat(value)
        if deadline.utcoffset() is None:
            return None
        return deadline.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _read_content(body: dict[str, object]) -> Content | None:
    """Return the content of a later answer "yes", or None if it is not usable.

    Each of the server, the tool and the requester is a non-empty string and the
    arguments an object: a null (arguments emptied) or a value of
    another type is no content.
    """
    server, tool = body.get("server"), body.get("tool")
    arguments, requester = body.get("arguments"), body.get("requester")
    if (
        isinstance(server, str)
        and server
        and isinstance(tool, str)
        and tool
        and isinstance(arguments, dict)
        and isinstance(requester, str)
        and requester
    ):
        return Content(server, tool, arguments, requester)
    return None


def _refusal(
    status: int | None, code: str, call_id: str = "", *, is_error_type: bool = False
) -> Answer:
    """Log that reststroke gave no usable answer; return the refusal.

    ``code`` is the code of the answer, or with ``is_error_type`` the class
    name of the error that stopped the exchange.
    """
    if code and not SHORT_CODE.fullmatch(code):
        code = UNSHOWN_CODE
    logger.warning(
        "reststroke gave no usable answer: status=%s error=%s",
        status,
        code,
        extra=log_fields(
            Event.RESTSTROKE_NO_USABLE_ANSWER,
            call_id=call_id or None,
            http_status=status,
            reason_code=None if is_error_type else code or None,
            error_type=code if is_error_type else None,
        ),
    )
    return Answer("no", error=NO_ANSWER)


def _read_answer(
    response: httpx2.Response,
    expected_status: int,
    with_content: bool = False,
    call_id: str = "",
) -> Answer:
    try:
        body = response.json()
    except ValueError:
        return _refusal(response.status_code, "invalid_json", call_id)
    if response.status_code != expected_status:
        code = body.get("error") if isinstance(body, dict) else None
        if (
            response.status_code in UNKNOWN_REQUESTER_STATUSES
            and code == UNKNOWN_REQUESTER
        ):
            logger.warning(
                "reststroke refused the call: unknown requester",
                extra=log_fields(Event.UNKNOWN_REQUESTER),
            )
            return Answer("no", reason=NOT_ALLOWED)
        return _refusal(
            response.status_code, code if isinstance(code, str) else "", call_id
        )
    if not isinstance(body, dict):
        return _refusal(response.status_code, "not_an_object", call_id)
    call = body.get("call")
    answer = body.get("answer")
    if not isinstance(call, str) or answer not in ANSWERS:
        return _refusal(response.status_code, "bad_answer", call_id)
    reason = ""
    if answer == "no":
        reason = body.get("reason", "")
        if not isinstance(reason, str):
            return _refusal(response.status_code, "bad_reason", call_id)
    requester = body.get("requester", "")
    if not isinstance(requester, str):
        return _refusal(response.status_code, "bad_requester", call_id)
    stable_id = body.get("stable_id", "")
    if not isinstance(stable_id, str):
        return _refusal(response.status_code, "bad_stable_id", call_id)
    deadline = None
    if answer == "pending":
        deadline = _read_deadline(body.get("deadline"))
        if deadline is None:
            return _refusal(response.status_code, "bad_deadline", call_id)
    content = _read_content(body) if with_content and answer == "yes" else None
    return Answer(
        answer,
        call=call,
        reason=reason,
        requester=requester,
        stable_id=stable_id,
        deadline=deadline,
        content=content,
    )


async def _send(
    config: GateConfig, method: str, path: str, **options: object
) -> httpx2.Response:
    """Send one request to reststroke, with the key of the gate."""
    url = config.reststroke_url.rstrip("/") + path
    identity = {"Authorization": f"Bearer {config.reststroke_key}"}
    async with asyncio.timeout(config.time_limit):
        # The trust reads SSL_CERT_FILE, else SSL_CERT_DIR, else the system store,
        # as the other links do. trust_env stays off: the proxies of the
        # environment are not used. The context is built for each request: a file
        # that changes or that cannot be read counts at once, and the truststore
        # context of httpx2 2.10 to 2.15 does not pile up its work.
        async with httpx2.AsyncClient(
            trust_env=False,
            verify=httpx2.create_ssl_context(trust_env=True),
            headers=identity,
            # No limit of httpx2 (5 seconds without activity by default): the
            # asyncio.timeout above is the only limit of the request.
            timeout=None,
        ) as client:
            return await client.request(method, url, **options)


async def _exchange(
    config: GateConfig,
    method: str,
    path: str,
    expected_status: int,
    with_content: bool = False,
    call_id: str = "",
    **options: object,
) -> Answer:
    try:
        response = await _send(config, method, path, **options)
        return _read_answer(response, expected_status, with_content, call_id)
    # Any failure, a timeout or a closed port included, is a refusal.
    except Exception as error:  # noqa: BLE001
        return _refusal(None, type(error).__name__, call_id, is_error_type=True)


async def send_call(config: GateConfig, body: dict[str, object]) -> Answer:
    """Send the arrival of a call; return its answer, or a refusal."""
    return await _exchange(
        config,
        "POST",
        "/calls/",
        201,
        content=json.dumps(body),
        headers={"Content-Type": "application/json"},
    )


async def ask_answer(config: GateConfig, call_id: str) -> Answer:
    """Ask the later answer of a call; return it, or a refusal.

    A "yes" has its ``content`` when reststroke gives a usable one.
    """
    return await _exchange(
        config,
        "GET",
        f"/calls/{quote(call_id, safe='')}/",
        200,
        with_content=True,
        call_id=call_id,
    )


async def ask_forward(config: GateConfig, call_id: str) -> Answer:
    """Ask to forward an accepted call; return the answer, or a refusal.

    Only "yes" lets the call reach the tool; it is given once.
    """
    return await _exchange(
        config,
        "POST",
        f"/calls/{quote(call_id, safe='')}/forward/",
        200,
        call_id=call_id,
        content="{}",
        headers={"Content-Type": "application/json"},
    )


# The statuses of a refused tool report: refusals of the content (the checks of
# reststroke, a body limit, the media type), so the same report gets the same
# answer again. Any other end of a report is unknown to the gate.
REFUSED_STATUSES = frozenset({400, 413, 415, 422})


class ToolsNotStored(Exception):
    """reststroke did not store the tools that the gate reported.

    The text holds only the status or the type of the error.

    Attributes:
        code: The code of a refused report, for the notice: the
            ``error`` of the answer when it is a short code, else
            ``status_<status>``. Empty when the outcome is unknown.
    """

    def __init__(self, text: str, code: str = "") -> None:
        super().__init__(text)
        self.code = code


def _refused_code(response: httpx2.Response) -> str:
    try:
        body = response.json()
    except (ValueError, RecursionError):
        body = None
    code = body.get("error") if isinstance(body, dict) else None
    if isinstance(code, str) and SHORT_CODE.fullmatch(code):
        return code
    return f"status_{response.status_code}"


async def report_tools(
    config: GateConfig, server: str, tools: list[dict[str, object]]
) -> None:
    """Report the tools that a tool server serves, so reststroke stores them.

    Args:
        config: The configuration of the gate.
        server: The name of the tool server in the configuration.
        tools: The MCP definition of each served tool, with its name.

    Raises:
        ToolsNotStored: reststroke did not answer 200. Its ``code`` is set when
            reststroke refused the report (400, 413, 415 or 422), and empty after
            another status, an error or the time limit.
    """
    try:
        response = await _send(
            config,
            "POST",
            "/tools/",
            content=json.dumps({"server": server, "tools": tools}),
            headers={"Content-Type": "application/json"},
        )
    # Any failure, a timeout or a closed port included, means no store.
    except Exception as error:  # noqa: BLE001
        raise ToolsNotStored(type(error).__name__) from None
    if response.status_code != 200:
        code = ""
        if response.status_code in REFUSED_STATUSES:
            code = _refused_code(response)
        raise ToolsNotStored(f"status={response.status_code}", code)


async def report_refused(config: GateConfig, server: str, code: str) -> None:
    """Tell reststroke that it refused the tool report of a server.

    reststroke then forgets the definitions of the tools of that server. The
    notice holds only the name of the server in the configuration and the code,
    no byte of the tool server. A notice that does not get 200 is only logged:
    the tool server stays closed, so the next list sends the report and the
    notice again.

    Args:
        config: The configuration of the gate.
        server: The name of the tool server in the configuration.
        code: The ``code`` of the ``ToolsNotStored`` of the report.
    """
    status = error_type = None
    try:
        response = await _send(
            config,
            "POST",
            "/tools/refused/",
            content=json.dumps({"server": server, "code": code}),
            headers={"Content-Type": "application/json"},
        )
    # Any failure, a timeout or a closed port included, is only logged.
    except Exception as error:  # noqa: BLE001
        error_type = type(error).__name__
        detail = f"error={error_type}"
    else:
        if response.status_code == 200:
            return
        status = response.status_code
        detail = f"status={status}"
    logger.warning(
        "reststroke did not take the notice of a refused tool report: server=%s %s",
        server,
        detail,
        extra=log_fields(
            Event.TOOL_REPORT_NOTICE_FAILED,
            server=server,
            http_status=status,
            error_type=error_type,
        ),
    )


async def report_outcome(
    config: GateConfig, call_id: str, outcome: str, *, stable_id: str
) -> None:
    """Report the outcome of a forwarded call: ``SUCCEEDED`` or ``FAILED``.

    The agent already has the result of the tool, so a report that fails is
    only logged, and it is not sent again: the call gets the outcome "unknown"
    after the delay. ``stable_id`` is not sent: it only names the call in the
    log line of a failed report.
    """
    try:
        response = await _send(
            config,
            "POST",
            f"/calls/{quote(call_id, safe='')}/outcome/",
            content=json.dumps({"outcome": outcome}),
            headers={"Content-Type": "application/json"},
        )
    # Any failure, a timeout or a closed port included, is only logged.
    except Exception as error:  # noqa: BLE001
        logger.warning(
            "reststroke did not store the outcome: error=%s",
            type(error).__name__,
            extra=log_fields(
                Event.OUTCOME_NOT_STORED,
                call_id=call_id,
                stable_id=stable_id,
                http_status=None,
                error_type=type(error).__name__,
            ),
        )
        return
    if response.status_code != 200:
        logger.warning(
            "reststroke did not store the outcome: status=%s",
            response.status_code,
            extra=log_fields(
                Event.OUTCOME_NOT_STORED,
                call_id=call_id,
                stable_id=stable_id,
                http_status=response.status_code,
                error_type=None,
            ),
        )


# The verdicts of ``check_agent_key``.
KEY_ACTIVE = "active"
KEY_DISABLED = "disabled"
KEY_ENDED = "ended"
KEY_UNKNOWN = "unknown"
KEY_NO_ANSWER = "no_answer"


def _key_verdict(response: httpx2.Response) -> str:
    """Return the verdict of the answer of reststroke to a key check.

    Only the documented answers count; any other answer is ``KEY_NO_ANSWER``,
    and a ``reststroke_no_usable_answer`` line gives its status and its code first.
    """
    status = response.status_code
    try:
        body = response.json()
    except (ValueError, RecursionError):
        _refusal(status, "invalid_json")
        return KEY_NO_ANSWER
    if not isinstance(body, dict):
        _refusal(status, "not_an_object" if status == 200 else "")
        return KEY_NO_ANSWER
    if status == 200:
        if body.get("answer") == "yes":
            return KEY_ACTIVE
        if body.get("answer") == "no":
            if body.get("reason") == AGENT_DISABLED:
                return KEY_DISABLED
            if body.get("reason") == AGENT_KEY_ENDED:
                return KEY_ENDED
        _refusal(status, "bad_answer")
        return KEY_NO_ANSWER
    code = body.get("error")
    if status == 403 and code == UNKNOWN_AGENT:
        return KEY_UNKNOWN
    _refusal(status, code if isinstance(code, str) else "")
    return KEY_NO_ANSWER


async def check_agent_key(config: GateConfig, key: str) -> str:
    """Ask reststroke whether ``key`` is the key of an agent that may call.

    Args:
        config: The configuration of the gate.
        key: The agent key from the ``Authorization`` header.

    Returns:
        ``KEY_ACTIVE``, ``KEY_DISABLED``, ``KEY_ENDED`` or ``KEY_UNKNOWN`` when
        reststroke gave one of its documented answers, else ``KEY_NO_ANSWER`` (an
        error, another answer or the time limit): the gate fails closed.
    """
    try:
        response = await _send(
            config,
            "POST",
            "/agents/check/",
            content=json.dumps({"agent_key": key}),
            headers={"Content-Type": "application/json"},
        )
    # Any failure, a timeout or a closed port included, is no answer.
    except Exception as error:  # noqa: BLE001
        _refusal(None, type(error).__name__, is_error_type=True)
        return KEY_NO_ANSWER
    return _key_verdict(response)
