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
    requester_claim = "email"
    client_ids = ["agent-program"]
    scopes = ["openid"]

The page "The config file of the gate" gives each key, whether it is
required, its default and its rule:
https://django-reststroke.readthedocs.io/en/latest/reference/gate-config.html
(``doc/reference/gate-config.md`` in the repository).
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
                extra=log_fields(Event.PLAIN_HTTP, config_field=name),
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
