"""The configuration of the gate, read from a TOML file at start.

Format::

    reststroke_url = "http://127.0.0.1:8000/reststroke/"
    reststroke_key_file = "/run/secrets/gate_key"
    time_limit = 5.0
    host = "127.0.0.1"
    port = 8100
    allowed_hosts = []

    [servers.docs]
    url = "http://127.0.0.1:9001/mcp"
    key_file = "/run/secrets/docs_key"

``reststroke_url`` is the prefix where the host includes ``reststroke.urls``.
``reststroke_key_file`` is the file that holds the key of the gate, which the
gate sends to reststroke in each request (ADR-004, "The identity of the gate").
``time_limit`` (seconds), ``host``, ``port`` and ``allowed_hosts`` are
optional; the values above are the defaults. ``allowed_hosts`` lists the host
names that an agent or a proxy puts in the Host header, besides 127.0.0.1,
``localhost``, ``::1`` and the local address of the connection, which the gate
always accepts; a request with another Host gets HTTP 421. Set it when the gate
listens on another address than 127.0.0.1 or runs behind a proxy. Each entry
is a host name with no ``*``, ``?``, ``[`` or space, because the check reads
each entry as a pattern; it is not empty and does not start with ``:``. Write an IPv6
address without brackets. Each table of ``servers`` is one tool server: its name, the
URL of its MCP endpoint and the file that holds its key. A relative
``key_file`` or ``reststroke_key_file`` is relative to the directory of the
config file. The key is the content of the file without the final newline. A
missing or empty file, a file that is not valid UTF-8 and a key that holds a
character outside visible ASCII (`!` to `~`) stop the gate at start, for the
key of the gate and for the key of each tool alike, so that no call goes to a
tool without its key and no request goes to reststroke without the key of the
gate.
"""

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

# An entry of allowed_hosts: the check of the Host header reads it as a pattern
# (fnmatch), so no "*", "?" or "[", and a blank entry or one that starts with a
# colon (an empty name before the port) would allow an empty Host.
HOST_ENTRY = re.compile(r"[^\s:*?\[][^\s*?\[]*")


class ConfigError(Exception):
    """A config file that the gate cannot use."""


@dataclass(frozen=True)
class ToolServer:
    """One tool server: its name, its MCP URL and its key."""

    name: str
    url: str
    key: str = field(repr=False)


@dataclass(frozen=True)
class GateConfig:
    """The settings of the gate."""

    reststroke_url: str
    reststroke_key: str = field(repr=False)
    time_limit: float = 5.0
    host: str = "127.0.0.1"
    port: int = 8100
    allowed_hosts: tuple[str, ...] = ()
    servers: tuple[ToolServer, ...] = ()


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


def _require(table: dict[str, object], name: str, kind: type, where: str) -> object:
    value = table.get(name)
    if not isinstance(value, kind) or isinstance(value, bool) or value == "":
        raise ConfigError(f"{where}: {name!r} must be a non-empty {kind.__name__}")
    return value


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
    reststroke_url = _require(data, "reststroke_url", str, "config")
    reststroke_key_file = _require(data, "reststroke_key_file", str, "config")
    reststroke_key = read_key(config_path.parent / str(reststroke_key_file))
    defaults = GateConfig(reststroke_url="", reststroke_key="")
    time_limit = data.get("time_limit", defaults.time_limit)
    if (
        not isinstance(time_limit, int | float)
        or isinstance(time_limit, bool)
        or time_limit <= 0
    ):
        raise ConfigError("config: 'time_limit' must be a positive number")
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
        if not isinstance(table, dict):
            raise ConfigError(f"{where}: must be a table")
        url = _require(table, "url", str, where)
        key_file = _require(table, "key_file", str, where)
        key = read_key(config_path.parent / str(key_file))
        servers.append(ToolServer(name=name, url=str(url), key=key))
    return GateConfig(
        reststroke_url=str(reststroke_url),
        reststroke_key=reststroke_key,
        time_limit=float(time_limit),
        host=host,
        port=port,
        allowed_hosts=tuple(allowed_hosts),
        servers=tuple(servers),
    )
