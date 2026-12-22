"""The configuration of the gate, read from a TOML file at start.

Format::

    reststroke_url = "http://127.0.0.1:8000/reststroke/"
    reststroke_key_file = "/run/secrets/gate_key"
    handle_secret_file = "/run/secrets/handle_secret"
    time_limit = 5.0
    host = "127.0.0.1"
    port = 8100
    allowed_hosts = []

    [logging]
    version = 1

    [logging.handlers.file]
    class = "logging.FileHandler"
    filename = "/var/log/reststroke-gate.log"

    [logging.root]
    handlers = ["file"]
    level = "INFO"

    [servers.docs]
    url = "http://127.0.0.1:9001/mcp"
    key_file = "/run/secrets/docs_key"

    [sign_in]
    issuer = "https://idp.example/realms/a"
    jwks_url = "https://idp.example/realms/a/protocol/openid-connect/certs"
    audience = "reststroke-gate"
    resource_url = "https://gate.example/mcp"
    requester_claim = "preferred_username"
    client_ids = ["agent-program"]
    scopes = ["openid"]

``reststroke_url`` is the prefix where the host includes ``reststroke.urls``.
``reststroke_key_file`` is the file that holds the key of the gate, which the
gate sends to reststroke in each request (ADR-004, "The identity of the gate").
``handle_secret_file`` is required. It is the file that holds the secret that
seals each handle (#527): ``rsg1:`` followed by 43 characters of base64url with
no padding (32 bytes), and an optional final newline. ``python -m
reststroke.gate.new_handle_secret <file>`` writes it. The prefix makes a gate key
copied in the file fail, because a gate key is also 43 characters of base64url
and reststroke keeps its hash, so it must not seal handles. The secret is kept
with the key files, out of the settings of Django. A missing setting, and a file
that is missing, empty, not UTF-8, without the prefix, with a character outside
the base64url alphabet, without 43 characters after the prefix or whose last
character sets the unused bits, stop the gate
at start with a line that names the file and never shows the secret. One secret
only: the handles that it sealed stop working when it changes.
``time_limit`` is the limit of each request of the gate to reststroke, not to a
tool server (see ``tool_time_limit`` below). It is in seconds: a finite number
above 0, with no ceiling; ``nan``, ``inf``, a negative number, a boolean, a text
and an integer too large for a float stop the gate at start. ``time_limit``,
``host``, ``port`` and ``allowed_hosts`` are
optional; the values above are the defaults. ``allowed_hosts`` lists the host
names that an agent or a proxy puts in the Host header, besides 127.0.0.1,
``localhost``, ``::1`` and the local address of the connection, which the gate
always accepts; a request with another Host gets HTTP 421. Set it when the gate
listens on another address than 127.0.0.1 or runs behind a proxy. Each entry
is a host name with no ``*``, ``?``, ``[`` or space, because the check reads
each entry as a pattern; it is not empty and does not start with ``:``. Write
an IPv6 address without brackets. Each table of ``servers`` is one tool server:
its name, the URL of its MCP endpoint and the file that holds its key, and two
optional keys:
``mcp_revision`` and ``tool_time_limit``. ``mcp_revision`` is the one MCP
revision that the gate speaks to that tool server, ``"2025-11-25"`` or
``"2026-07-28"``, for its list and for both paths of a call. With no key it is
``"2025-11-25"``, also for a tool server that speaks both: the gate never changes
the revision by itself, because a server can describe a tool differently in each
revision, and the tool then goes to review. A person decides when, so the host
writes the key. The gate does not try the other revision when the first one
fails, and it does not change to 2026-07-28 when the server offers it. A value
that is not one of the two revisions, or not a text, stops the gate at start
with ``server '<name>': 'mcp_revision' must be one of ...``. A tool server
that agrees on another revision, an older one such as 2025-06-18 or 2024-11-05
included, is refused: the gate closes the connection, with no fallback to what
the server offers. A wrong revision gives an empty tool list for that server
and one log line for each list (see ``GateMiddleware.on_list_tools``), and a
call gives the agent ``Unknown tool``, or ``forward_failed`` when an earlier
list passed; the tool server gets no call. The key sets what the gate speaks
toward a tool server only: the revisions that an agent may speak do not change.
``tool_time_limit`` is the limit in seconds of each operation toward that tool
server (the connect and then a list of its tools, also the one
that the gate runs to find a called tool, or the connect and then the call; at
the come back on a 2026-07-28 link, the connect, the list of all the pages of
its tools, which the call needs for a marked argument, and the call), a finite
number above 0 with the same bad values as ``time_limit``; a bad value stops the
gate at start. With none, nothing bounds the time of a call toward that server.
The defaults of FastMCP stay (30 s to connect, 300 s to read), so that a long
tool call is not cut, but the 300 s bound each wait for data, not the call: a
tool server that sends an event at least once every 300 s keeps the call and its
agent waiting with no end, and so does one that ends its stream after an event,
because the MCP library opens the stream again each time. Set a
``tool_time_limit`` for a server that must not hold a call. At the end of
the limit during a forward (the list before the call included), the agent gets
``forward_failed``, the gate reports no outcome and does not send the call
again, because the call may have run (at the end of the limit during that list,
it has not run, and the gate does not send it either). During the list, the
tool server stays closed, as for any failure of the list. When the tool server
does not answer the close of the session either, FastMCP waits up to 5 s more
(``client_disconnect_timeout``). One call of an agent can make several of these
operations (FastMCP lists the tools again before it answers ``Unknown tool``,
and the call follows a list), each with its own limit and its own close; at the
end of the limit during a list, the agent gets the FastMCP error
``Unknown tool``, or ``no_answer`` when FastMCP still finds the tool in its
cache of 300 seconds. A relative ``key_file`` or ``reststroke_key_file`` is
relative to the directory of the config file. The key is the content of the
file without the final newline. A missing or empty file, a file that is not
valid UTF-8 and a key that holds a character outside visible ASCII (`!` to
`~`) stop the gate at start, for the key of the gate and for the key of each
tool alike, so that no call goes to a tool without its key and no request goes
to reststroke without the key of the gate.

The table ``[logging]`` is optional. It is a dictionary of
``logging.config.dictConfig``, the form of the ``LOGGING`` setting of Django: the
level, the format and the handlers of each logger. Without it, the gate logs at
the level INFO to standard error, in the default format of
``logging.basicConfig``. The setup holds for the loggers of FastMCP and uvicorn
too. A table that is not a dictionary of ``dictConfig``, or that names a class
or a file that the gate cannot use, stops the gate at start with ``gate not
started: logging: ...``. See ``reststroke.gate.log_setup``.

The table ``[sign_in]`` is optional. Without it, the gate works with the agent
key only. When it is present, each key is required, and a missing key or a bad
value stops the gate at start with ``gate not started: config: ...``, because
no safe default exists for an issuer or an audience:

``issuer``
    The ``iss`` of the tokens, as an exact string. The gate compares the string
    as it is and does not change it, so ``http://idp.example/realms/a`` and
    ``http://idp.example/realms/a/`` differ.
``jwks_url``
    The URL of the signing keys of the authorization server. It can use another
    host than ``issuer``, so that a gate in a container reaches the server by
    an internal name.
``audience``
    The value that the authorization server puts in ``aud`` for this gate. It is
    not empty, because the token library skips the audience check when it is
    empty, and MCP requires the check.
``resource_url``
    The URL of the gate as the agent programs use it, path included. It must
    end with ``/mcp``, with no query and no final slash: the gate gives it as
    ``resource`` in its metadata, and a client refuses metadata whose
    ``resource`` differs from the URL that it used (RFC 9728). The gate does not
    change the value. A gate that a proxy serves at another path cannot use the
    sign-in mode.
``requester_claim``
    The claim whose value is the user name of the requester in reststroke,
    because reststroke finds a person by user name.
``client_ids``
    A non-empty list of the client IDs of the agent programs that may send
    tokens, so that a token that another app got for the same user does not
    open the gate.
``scopes``
    Optional. A non-empty list of scope tokens that the gate publishes as
    ``scopes_supported`` in its protected resource metadata. The default is
    ``["openid"]``, which OpenID Connect servers such as Keycloak accept; another
    authorization server can need its own scope. The list is never empty: RFC
    9728 (section 3.2) omits a parameter that has no value, and an empty list
    makes the MCP client SDK ask for the scope ``" offline_access"``, with a
    blank, which the server refuses. A token is not empty and holds only
    printable ASCII characters other than space, the double quote and the
    backslash (RFC 6749, section 3.3).

A name that the gate does not know stops the gate at start, at the top of the
file and inside ``[sign_in]``, with ``gate not started: config: unknown table
or key 'signin'``. The table ``[sign_in]`` is optional, so the gate cannot tell
a file with no sign-in from a misspelt table, and a gate that started in key
mode by mistake would refuse each agent program only at its first request.
The message holds the name, never a value. A new key of the config needs its
name in ``TOP_LEVEL_NAMES``, ``SIGN_IN_NAMES`` or ``SERVER_NAMES``.

A table ``[servers.<name>]`` follows the same rule: a key other than ``url``,
``key_file``, ``mcp_revision`` and ``tool_time_limit`` stops the gate at start
with ``gate not started: config: server 'docs': unknown table or key
'time_limit'``, so that a ``time_limit`` typed there (it is the limit toward
reststroke, not toward a tool server) does not pass unseen. The message holds
the key and the server, never a value, because a value typed under a wrong name
can be a secret.

The name of a server starts each tool name that the agent sees
(``<server>_<tool>``), and MCP allows in a tool name only ASCII letters, digits,
``_``, ``-`` and ``.``, from 1 to 128 characters. So the name of a server has 1
to 126 characters of these kinds (the ``_`` and one character of the tool
follow), else the gate stops at start with a message that names the server and
the allowed characters. A full name over 128 characters can still reach the
agent, because the gate learns the tool names only at the list.

The ``url`` of a server is an absolute ``http`` or ``https`` URL with a host,
else the gate stops at start with a message that names the server and the key.
It holds no user and no password (``user:password@host``),
or the gate stops at start with a message that names the server and the key,
never the value, because the value holds the password. The HTTP client would send
them as ``Authorization: Basic``, in place of the tool key as ``Authorization:
Bearer``, so a tool server that checks its key would refuse each request, and
the log would show the password. A ``url`` with neither starts the gate as before.

``issuer``, ``jwks_url`` and ``resource_url`` are absolute ``http`` or ``https``
URLs with a host and no fragment (RFC 8707 asks for an absolute URI with no
fragment). MCP requires HTTPS for the authorization server, and whoever changes
the answer of ``jwks_url`` on the link can sign a token that the gate accepts,
so an ``http`` URL stops the gate at start, with a message that names the key
and ``allow_plain_http``, unless the table sets ``allow_plain_http = true`` (a
TOML boolean, false when missing; any other value stops the gate). The key is
for a setup on one machine; with it, each ``http`` URL writes one WARNING at
start (``log_plain_http``), so that the setup stays visible in the logs.
"""

import base64
import logging
import math
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import SplitResult, urlsplit

from reststroke.gate.revisions import LINK_REVISIONS, SESSION_REVISION
from reststroke.utils.log_fields import (
    Event,
    log_fields,
)

logger = logging.getLogger(__name__)

# The path that the gate serves the MCP endpoint at; a sign-in resource_url ends
# with it.
MCP_SUFFIX = "/mcp"

TIME_LIMIT_MESSAGE = "config: 'time_limit' must be a finite positive number of seconds"
TOOL_TIME_LIMIT_MESSAGE = (
    "{where}: 'tool_time_limit' must be a finite positive number of seconds"
)
# The name of a tool server: the agent sees each tool as "<server>_<tool>", and MCP
# allows 1 to 128 characters of these kinds in a tool name. 126 leaves room for the
# "_" and one character of the tool.
SERVER_NAME = re.compile(r"[A-Za-z0-9_.-]{1,126}")
SERVER_NAME_MESSAGE = (
    "config: server {name!r}: the name must have 1 to 126 characters, only ASCII "
    "letters, digits, '_', '-' and '.', because the agent sees each tool as "
    "<server>_<tool>"
)
SERVER_URL_MESSAGE = "{where}: 'url' must be an absolute http or https URL with a host"
URL_CREDENTIALS_MESSAGE = (
    "{where}: 'url' must hold no user and no password: the HTTP client would "
    "send them as 'Authorization: Basic' in place of the tool key of 'key_file'"
)
MCP_REVISION_MESSAGE = "{where}: 'mcp_revision' must be one of {revisions}"

# An entry of allowed_hosts: the check of the Host header reads it as a pattern
# (fnmatch), so no "*", "?" or "[", and a blank entry or one that starts with a
# colon (an empty name before the port) would allow an empty Host.
HOST_ENTRY = re.compile(r"[^\s:*?\[][^\s*?\[]*")

# A scope token (RFC 6749, section 3.3): printable ASCII characters other than
# space, the double quote and the backslash.
SCOPE_TOKEN = re.compile(r"[\x21\x23-\x5b\x5d-\x7e]+")


# The handle secret file: this prefix, then the 32 bytes in 43 characters of
# base64url with no padding. The prefix tells it from a gate key, which is also
# 43 characters of base64url.
HANDLE_SECRET_PREFIX = "rsg1:"
HANDLE_SECRET_BODY = re.compile(r"[A-Za-z0-9_-]{43}")

# The names of the config that the gate reads; any other name stops the start.
TOP_LEVEL_NAMES = frozenset(
    {
        "reststroke_url",
        "reststroke_key_file",
        "handle_secret_file",
        "time_limit",
        "host",
        "port",
        "allowed_hosts",
        "servers",
        "sign_in",
        "logging",
    }
)
SERVER_NAMES = frozenset({"url", "key_file", "mcp_revision", "tool_time_limit"})
SIGN_IN_NAMES = frozenset(
    {
        "issuer",
        "jwks_url",
        "audience",
        "resource_url",
        "requester_claim",
        "client_ids",
        "scopes",
        "allow_plain_http",
    }
)


class ConfigError(Exception):
    """A config file that the gate cannot use."""


@dataclass(frozen=True)
class ToolServer:
    """One tool server: its name, its MCP URL, its key, its limit and its revision.

    ``time_limit`` is the time in seconds that one operation toward this tool
    server may take (a list, or a forward); ``None`` keeps the FastMCP defaults.
    ``mcp_revision`` is the one MCP revision that the gate speaks to this tool
    server, for the list and for both paths of a call. A tool server that agrees
    on another revision is refused.
    """

    name: str
    url: str
    key: str = field(repr=False)
    time_limit: float | None = None
    mcp_revision: str = SESSION_REVISION


@dataclass(frozen=True)
class SignInConfig:
    """The settings of the sign-in mode: who signs the tokens and who may send them."""

    issuer: str
    jwks_url: str
    audience: str
    resource_url: str
    requester_claim: str
    client_ids: tuple[str, ...]
    scopes: tuple[str, ...] = ("openid",)


@dataclass(frozen=True)
class GateConfig:
    """The settings of the gate."""

    reststroke_url: str
    reststroke_key: str = field(repr=False)
    handle_secret: bytes = field(repr=False)
    time_limit: float = 5.0
    host: str = "127.0.0.1"
    port: int = 8100
    allowed_hosts: tuple[str, ...] = ()
    servers: tuple[ToolServer, ...] = ()
    sign_in: SignInConfig | None = None
    logging: dict[str, object] | None = field(default=None, repr=False)


def read_key(path: Path) -> str:
    """Return the key in a file, without the final newline (LF or CRLF).

    This is the one rule of the key files, for the gate and for each tool.

    Args:
        path: The key file.

    Returns:
        The key: UTF-8 text of visible ASCII characters (`!` to `~`) only.

    Raises:
        ConfigError: The file cannot be read, is not valid UTF-8, is empty, or
            holds another character. The message never holds the key.
    """
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ConfigError(
            f"cannot read the key file {path}: {error.strerror}"
        ) from None
    try:
        key = raw.decode("utf-8").removesuffix("\n").removesuffix("\r")
    except UnicodeDecodeError:
        raise ConfigError(f"the key file {path} is not valid UTF-8") from None
    if not key:
        raise ConfigError(f"the key file {path} is empty")
    if not all("!" <= char <= "~" for char in key):
        raise ConfigError(
            f"the key file {path} must hold only visible ASCII "
            "characters (no space, line break or other character)"
        )
    return key


def read_handle_secret(path: Path) -> bytes:
    """Return the 32 bytes of the handle secret in a file.

    Args:
        path: The handle secret file.

    Returns:
        The secret: the 32 bytes that follow the prefix ``rsg1:`` in base64url
        with no padding.

    Raises:
        ConfigError: The file cannot be read, is not valid UTF-8, is empty, has
            no prefix, or does not hold exactly 43 characters of the base64url
            alphabet after it. The message never holds the secret.
    """
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ConfigError(
            f"cannot read the handle secret file {path}: {error.strerror}"
        ) from None
    try:
        text = raw.decode("utf-8").removesuffix("\n").removesuffix("\r")
    except UnicodeDecodeError:
        raise ConfigError(f"the handle secret file {path} is not valid UTF-8") from None
    if not text:
        raise ConfigError(f"the handle secret file {path} is empty")
    body = text.removeprefix(HANDLE_SECRET_PREFIX)
    if body == text or not HANDLE_SECRET_BODY.fullmatch(body):
        raise ConfigError(
            f"the handle secret file {path} must hold {HANDLE_SECRET_PREFIX} "
            "and 43 characters of base64url (made by "
            "python -m reststroke.gate.new_handle_secret)"
        )
    secret = base64.urlsafe_b64decode(body + "=")
    if base64.urlsafe_b64encode(secret).decode().rstrip("=") != body:
        raise ConfigError(f"the handle secret file {path} is not a canonical secret")
    return secret


def _require(table: dict[str, object], name: str, kind: type, where: str) -> object:
    value = table.get(name)
    if not isinstance(value, kind) or isinstance(value, bool) or value == "":
        raise ConfigError(f"{where}: {name!r} must be a non-empty {kind.__name__}")
    return value


def _http_url(value: str, message: str) -> SplitResult:
    """Return ``value`` split, or raise ``ConfigError(message)``.

    A good value is an absolute ``http`` or ``https`` URL with a host and a
    port that parses. ``message`` never holds the value.
    """
    try:
        parts = urlsplit(value)
        host = parts.hostname
        _ = parts.port
    except ValueError:
        raise ConfigError(message) from None
    if parts.scheme not in ("http", "https") or not host:
        raise ConfigError(message)
    return parts


def _url(table: dict[str, object], name: str) -> str:
    value = str(_require(table, name, str, "config: [sign_in]"))
    message = (
        f"config: [sign_in]: {name!r} must be an absolute http or https URL "
        "with a host and no fragment"
    )
    _http_url(value, message)
    if "#" in value:
        raise ConfigError(message)
    return value


def log_plain_http(sign_in: SignInConfig) -> None:
    """Write one WARNING for each sign-in URL that uses plain http.

    The start calls it after the logging setup of the host is applied, so that
    the lines reach the handlers of the host and not the start setup.
    """
    for name in ("issuer", "jwks_url", "resource_url"):
        if urlsplit(getattr(sign_in, name)).scheme == "http":
            logger.warning(
                "[sign_in] %s uses plain http: MCP requires HTTPS for the "
                "authorization server; use http on one machine only",
                name,
                extra=log_fields(Event.PLAIN_HTTP, field=name),
            )


def _time_limit(value: object, message: str) -> float:
    """Return ``value`` as a float, or raise ``ConfigError(message)``.

    A good value is a finite number of seconds above 0: a boolean, a text, an
    integer too large for a float, ``nan``, ``inf`` and a number of 0 or less
    are refused.
    """
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise ConfigError(message)
    try:
        seconds = float(value)
    except OverflowError:
        raise ConfigError(message) from None
    if not math.isfinite(seconds) or seconds <= 0:
        raise ConfigError(message)
    return seconds


def _mcp_revision(value: object, where: str) -> str:
    """Return ``value`` if it names one of the accepted revisions, else raise."""
    if not isinstance(value, str) or value not in LINK_REVISIONS:
        revisions = " or ".join(f'"{revision}"' for revision in LINK_REVISIONS)
        raise ConfigError(MCP_REVISION_MESSAGE.format(where=where, revisions=revisions))
    return value


def _reject_unknown(
    table: dict[str, object], known: frozenset[str], where: str
) -> None:
    for name in table:
        if name not in known:
            raise ConfigError(f"config: {where}unknown table or key {name!r}")


def _sign_in(data: dict[str, object]) -> SignInConfig | None:
    if "sign_in" not in data:
        return None
    table = data["sign_in"]
    if not isinstance(table, dict):
        raise ConfigError("config: [sign_in] must be a table")
    _reject_unknown(table, SIGN_IN_NAMES, "[sign_in]: ")
    allow_plain_http = table.get("allow_plain_http", False)
    if not isinstance(allow_plain_http, bool):
        raise ConfigError(
            "config: [sign_in]: 'allow_plain_http' must be a boolean (true or false)"
        )
    issuer = _url(table, "issuer")
    jwks_url = _url(table, "jwks_url")
    resource_url = _url(table, "resource_url")
    if not allow_plain_http:
        for name, url in (
            ("issuer", issuer),
            ("jwks_url", jwks_url),
            ("resource_url", resource_url),
        ):
            if urlsplit(url).scheme == "http":
                raise ConfigError(
                    f"config: [sign_in]: {name!r} uses plain http: use https, "
                    "or set 'allow_plain_http = true' on one machine only"
                )
    if not resource_url.endswith(MCP_SUFFIX):
        raise ConfigError(
            f"config: [sign_in]: 'resource_url' must end with {MCP_SUFFIX}"
        )
    audience = str(_require(table, "audience", str, "config: [sign_in]"))
    requester_claim = str(_require(table, "requester_claim", str, "config: [sign_in]"))
    client_ids = table.get("client_ids")
    if (
        not isinstance(client_ids, list)
        or not client_ids
        or not all(isinstance(item, str) and item for item in client_ids)
    ):
        raise ConfigError(
            "config: [sign_in]: 'client_ids' must be a non-empty list of non-empty str"
        )
    scopes = table.get("scopes", ["openid"])
    if (
        not isinstance(scopes, list)
        or not scopes
        or not all(
            isinstance(item, str) and SCOPE_TOKEN.fullmatch(item) for item in scopes
        )
    ):
        raise ConfigError(
            "config: [sign_in]: 'scopes' must be a non-empty list of scope tokens "
            "(printable ASCII, no space, no quote, no backslash)"
        )
    return SignInConfig(
        issuer=issuer,
        jwks_url=jwks_url,
        audience=audience,
        resource_url=resource_url,
        requester_claim=requester_claim,
        client_ids=tuple(client_ids),
        scopes=tuple(scopes),
    )


def load_config(path: str | Path) -> GateConfig:
    """Read the config file and the key files; raise ``ConfigError`` on a problem."""
    config_path = Path(path)
    try:
        with config_path.open("rb") as file:
            data = tomllib.load(file)
    except OSError as error:
        raise ConfigError(f"cannot read {config_path}: {error.strerror}") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{config_path} is not valid TOML: {error}") from None
    _reject_unknown(data, TOP_LEVEL_NAMES, "")
    reststroke_url = _require(data, "reststroke_url", str, "config")
    reststroke_key_file = _require(data, "reststroke_key_file", str, "config")
    reststroke_key = read_key(config_path.parent / str(reststroke_key_file))
    handle_secret_file = _require(data, "handle_secret_file", str, "config")
    handle_secret = read_handle_secret(config_path.parent / str(handle_secret_file))
    defaults = GateConfig(reststroke_url="", reststroke_key="", handle_secret=b"")
    time_limit = _time_limit(
        data.get("time_limit", defaults.time_limit), TIME_LIMIT_MESSAGE
    )
    host = data.get("host", defaults.host)
    if not isinstance(host, str) or not host:
        raise ConfigError("config: 'host' must be a non-empty str")
    port = data.get("port", defaults.port)
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
        raise ConfigError("config: 'port' must be an integer from 0 to 65535")
    allowed_hosts = data.get("allowed_hosts", [])
    if not isinstance(allowed_hosts, list) or not all(
        isinstance(entry, str) and HOST_ENTRY.fullmatch(entry)
        for entry in allowed_hosts
    ):
        raise ConfigError(
            "config: 'allowed_hosts' must be a list of host names with no "
            "'*', '?', '[' or space, none empty and none starting with ':'"
        )
    tables = data.get("servers", {})
    if not isinstance(tables, dict) or not tables:
        raise ConfigError("config: at least one [servers.<name>] table is required")
    servers = []
    for name, table in tables.items():
        where = f"server {name!r}"
        if not SERVER_NAME.fullmatch(name):
            raise ConfigError(SERVER_NAME_MESSAGE.format(name=name))
        if not isinstance(table, dict):
            raise ConfigError(f"{where}: must be a table")
        _reject_unknown(table, SERVER_NAMES, f"{where}: ")
        url = str(_require(table, "url", str, where))
        parts = _http_url(url, SERVER_URL_MESSAGE.format(where=where))
        if "@" in parts.netloc:
            raise ConfigError(URL_CREDENTIALS_MESSAGE.format(where=where))
        key_file = _require(table, "key_file", str, where)
        key = read_key(config_path.parent / str(key_file))
        tool_time_limit = None
        if "tool_time_limit" in table:
            tool_time_limit = _time_limit(
                table["tool_time_limit"], TOOL_TIME_LIMIT_MESSAGE.format(where=where)
            )
        mcp_revision = _mcp_revision(table.get("mcp_revision", SESSION_REVISION), where)
        servers.append(
            ToolServer(
                name=name,
                url=url,
                key=key,
                time_limit=tool_time_limit,
                mcp_revision=mcp_revision,
            )
        )
    sign_in = _sign_in(data)
    logging_setup = data.get("logging")
    if logging_setup is not None and not isinstance(logging_setup, dict):
        raise ConfigError("config: 'logging' must be a table")
    return GateConfig(
        reststroke_url=str(reststroke_url),
        reststroke_key=reststroke_key,
        handle_secret=handle_secret,
        time_limit=time_limit,
        host=host,
        port=port,
        allowed_hosts=tuple(allowed_hosts),
        servers=tuple(servers),
        sign_in=sign_in,
        logging=logging_setup,
    )
