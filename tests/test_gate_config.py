import json
import logging
from pathlib import Path

import pytest

from reststroke.gate import config as config_module
from reststroke.gate.config import (
    ConfigError,
    SignInConfig,
    load_config,
    log_plain_http,
)

SECRET_BODY = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"
SECRET = bytes(range(32))


def write_config(
    tmp_path,
    key_text="key-7f3a\n",
    gate_key_text="gate-9c2e\n",
    secret_text=f"rsg1:{SECRET_BODY}\n",
    secret_setting=True,
):
    files = (
        ("docs.key", key_text),
        ("gate.key", gate_key_text),
        ("handle.secret", secret_text),
    )
    for name, text in files:
        if text is not None:
            (tmp_path / name).write_text(text)
    path = tmp_path / "gate.toml"
    setting = 'handle_secret_file = "handle.secret"\n' if secret_setting else ""
    path.write_text(
        'reststroke_url = "http://127.0.0.1:8000/reststroke/"\n'
        'reststroke_key_file = "gate.key"\n'
        f"{setting}"
        "[servers.docs]\n"
        'url = "http://127.0.0.1:9001/mcp"\n'
        'key_file = "docs.key"\n'
    )
    return path


def test_the_key_comes_from_its_file(tmp_path):
    config = load_config(write_config(tmp_path))
    assert config.reststroke_url == "http://127.0.0.1:8000/reststroke/"
    assert config.reststroke_key == "gate-9c2e"
    assert config.time_limit == 5.0
    assert (config.host, config.port) == ("127.0.0.1", 8100)
    (server,) = config.servers
    assert (server.name, server.url) == ("docs", "http://127.0.0.1:9001/mcp")
    assert server.key == "key-7f3a"


@pytest.mark.parametrize("text", [None, ""], ids=["missing-gate", "empty-gate"])
def test_a_missing_or_empty_key_file_stops_the_gate(tmp_path, text):
    with pytest.raises(ConfigError):
        load_config(write_config(tmp_path, gate_key_text=text))


def test_the_handle_secret_comes_from_its_file_and_is_not_in_the_repr(tmp_path):
    config = load_config(write_config(tmp_path))

    assert config.handle_secret == SECRET
    assert SECRET_BODY not in repr(config)
    assert repr(SECRET) not in repr(config)


@pytest.mark.parametrize("ending", ["", "\r\n"], ids=["none", "crlf"])
def test_the_handle_secret_has_no_final_line_ending(tmp_path, ending):
    path = write_config(tmp_path, secret_text=f"rsg1:{SECRET_BODY}{ending}")

    assert load_config(path).handle_secret == SECRET


BAD_SECRETS = {
    "missing-file": None,
    "empty": "",
    "gate-key-copied": SECRET_BODY + "\n",
    "plus-outside-the-alphabet": "rsg1:" + SECRET_BODY[:-1] + "+\n",
    "42-characters": "rsg1:" + SECRET_BODY[:-1] + "\n",
    "44-characters": "rsg1:" + SECRET_BODY + "A\n",
    "unused-bits-set": "rsg1:" + SECRET_BODY[:-1] + "9\n",
}


@pytest.mark.parametrize("case", BAD_SECRETS)
def test_a_bad_handle_secret_file_stops_the_gate_and_names_the_file_only(
    tmp_path, case
):
    path = write_config(tmp_path, secret_text=BAD_SECRETS[case])

    with pytest.raises(ConfigError) as error:
        load_config(path)

    assert str(tmp_path / "handle.secret") in str(error.value)
    assert SECRET_BODY[:20] not in str(error.value)


def test_a_handle_secret_file_that_is_not_utf_8_stops_the_gate(tmp_path):
    path = write_config(tmp_path)
    (tmp_path / "handle.secret").write_bytes(b"rsg1:\xff\xfe")

    with pytest.raises(ConfigError, match="not valid UTF-8"):
        load_config(path)


def test_a_missing_handle_secret_setting_stops_the_gate(tmp_path):
    with pytest.raises(ConfigError, match="'handle_secret_file'"):
        load_config(write_config(tmp_path, secret_setting=False))


def test_the_key_is_not_in_the_repr(tmp_path):
    config = load_config(write_config(tmp_path))
    assert "key-7f3a" not in repr(config)
    assert "gate-9c2e" not in repr(config)
    assert "key-7f3a" not in repr(config.servers[0])


@pytest.mark.parametrize("ending", ["", "\r\n"], ids=["none", "crlf"])
def test_the_key_has_no_final_line_ending(tmp_path, ending):
    config = load_config(write_config(tmp_path, key_text="key-7f3a" + ending))
    assert config.servers[0].key == "key-7f3a"


BAD_KEY_FILES = {
    "two-lf-tool": ("docs.key", b"secret-1\n\n"),
    "cr-crlf-tool": ("docs.key", b"secret-1\r\r\n"),
    "nul-tool": ("docs.key", b"secret\x002"),
    "space-tool": ("docs.key", b"secret 3"),
    "non-ascii-tool": ("docs.key", "secret-\u00e9".encode()),
    "tab-tool": ("docs.key", b"sec\tret"),
    "not-utf-8-tool": ("docs.key", b"secret-\xff\xfe"),
    "not-utf-8-gate": ("gate.key", b"secret-\xff\xfe"),
}


@pytest.mark.parametrize("case", BAD_KEY_FILES)
def test_a_bad_key_file_stops_the_gate_without_showing_the_key(tmp_path, case):
    name, content = BAD_KEY_FILES[case]
    path = write_config(tmp_path)
    (tmp_path / name).write_bytes(content)
    with pytest.raises(ConfigError) as error:
        load_config(path)
    assert "secret" not in str(error.value)


def test_allowed_hosts_defaults_to_empty_and_is_read_as_a_list(tmp_path):
    assert load_config(write_config(tmp_path)).allowed_hosts == ()
    path = write_config(tmp_path)
    path.write_text(
        'allowed_hosts = ["gate", "gate.example", "fd00::1"]\n' + path.read_text()
    )
    assert load_config(path).allowed_hosts == ("gate", "gate.example", "fd00::1")


@pytest.mark.parametrize(
    "value",
    [
        '"gate"',
        '["gate", 1]',
        '[""]',
        '["*"]',
        '["g?te"]',
        '["[ab]"]',
        '[" "]',
        '[":8100"]',
    ],
    ids=[
        "string",
        "number",
        "empty",
        "star",
        "question",
        "bracket",
        "blank",
        "colon-first",
    ],
)
def test_a_bad_allowed_hosts_stops_the_gate(tmp_path, value):
    path = write_config(tmp_path)
    path.write_text(f"allowed_hosts = {value}\n" + path.read_text())
    with pytest.raises(ConfigError, match="config: 'allowed_hosts'"):
        load_config(path)


MISSING = object()

SIGN_IN = {
    "issuer": "https://idp.example/realms/a",
    "jwks_url": "https://idp.example/realms/a/certs",
    "audience": "reststroke-gate",
    "resource_url": "https://gate.example/mcp",
    "requester_claim": "preferred_username",
    "client_ids": ["agent-program"],
}


def sign_in_config(tmp_path, **changes):
    values = {**SIGN_IN, **changes}
    lines = [
        f"{key} = {json.dumps(value)}"
        for key, value in values.items()
        if value is not MISSING
    ]
    path = write_config(tmp_path)
    path.write_text(path.read_text() + "[sign_in]\n" + "\n".join(lines) + "\n")
    return path


def test_a_full_sign_in_table_is_read(tmp_path):
    config = load_config(sign_in_config(tmp_path))
    assert config.sign_in == SignInConfig(
        issuer="https://idp.example/realms/a",
        jwks_url="https://idp.example/realms/a/certs",
        audience="reststroke-gate",
        resource_url="https://gate.example/mcp",
        requester_claim="preferred_username",
        client_ids=("agent-program",),
        scopes=("openid",),
    )


@pytest.mark.parametrize(
    ("scopes", "expected"),
    [
        (MISSING, ("openid",)),
        (["openid", "email"], ("openid", "email")),
    ],
    ids=["default", "given"],
)
def test_the_scopes_default_to_openid(tmp_path, scopes, expected):
    config = load_config(sign_in_config(tmp_path, scopes=scopes))
    assert config.sign_in.scopes == expected


@pytest.mark.parametrize(
    "scopes",
    [
        "openid",
        [],
        [""],
        ["open id"],
        ['a"b'],
        ["a\\b"],
        ["a\tb"],
        ["é"],
        ["a\x7f"],
        [1],
        ["openid", ""],
    ],
    ids=[
        "string",
        "empty-list",
        "empty-item",
        "space",
        "quote",
        "backslash",
        "tab",
        "non-ascii",
        "delete-character",
        "not-str",
        "one-bad",
    ],
)
def test_a_bad_scopes_value_stops_the_gate(tmp_path, scopes):
    with pytest.raises(ConfigError, match=r"config: \[sign_in\]: 'scopes'"):
        load_config(sign_in_config(tmp_path, scopes=scopes))


def test_no_sign_in_table_leaves_sign_in_off(tmp_path):
    assert load_config(write_config(tmp_path)).sign_in is None


@pytest.mark.parametrize("key", list(SIGN_IN))
def test_a_missing_sign_in_key_stops_the_gate(tmp_path, key):
    with pytest.raises(ConfigError, match=rf"config: \[sign_in\]: '{key}'"):
        load_config(sign_in_config(tmp_path, **{key: MISSING}))


@pytest.mark.parametrize(
    "changes",
    [
        {"issuer": ""},
        {"client_ids": []},
        {"client_ids": "app"},
        {"client_ids": [""]},
        {"resource_url": "gate.example/mcp"},
        {"resource_url": "ftp://gate.example/mcp"},
        {"resource_url": "https://gate.example/mcp#part"},
        {"resource_url": "https://gate.example/mcp/"},
        {"resource_url": "https://gate.example"},
        {"resource_url": "https://gate.example/other"},
        {"resource_url": "https://gate.example/mcp?a=1"},
        {"issuer": "http://[::1"},
        {"issuer": "http://h:99999999/a"},
    ],
    ids=[
        "empty-issuer",
        "no-client-ids",
        "client-ids-string",
        "empty-client-id",
        "no-scheme",
        "ftp-scheme",
        "fragment",
        "resource-final-slash",
        "resource-no-path",
        "resource-other-path",
        "resource-query",
        "bad-bracket",
        "port-out-of-range",
    ],
)
def test_a_bad_sign_in_value_stops_the_gate(tmp_path, changes):
    with pytest.raises(ConfigError, match=r"config: \[sign_in\]"):
        load_config(sign_in_config(tmp_path, **changes))


def test_a_sign_in_that_is_not_a_table_stops_the_gate(tmp_path):
    path = write_config(tmp_path)
    path.write_text('sign_in = "yes"\n' + path.read_text())
    with pytest.raises(ConfigError, match=r"config: \[sign_in\] must be a table"):
        load_config(path)


@pytest.mark.parametrize("name", ["signin", "sign-in", "port_number"])
def test_an_unknown_top_level_name_stops_the_gate(tmp_path, name):
    path = write_config(tmp_path)
    path.write_text(f"[{name}]\nissuer = 'x'\n" + path.read_text())
    with pytest.raises(ConfigError, match=f"config: unknown table or key '{name}'"):
        load_config(path)


def test_an_unknown_sign_in_key_stops_the_gate_without_showing_its_value(tmp_path):
    path = sign_in_config(tmp_path, scope="secret-value")
    with pytest.raises(ConfigError) as error:
        load_config(path)
    assert "config: [sign_in]: unknown table or key 'scope'" in str(error.value)
    assert "secret-value" not in str(error.value)


HTTP_URLS = {
    "issuer": "http://idp.example/realms/a",
    "jwks_url": "http://idp.example/realms/a/certs",
    "resource_url": "http://gate.example/mcp",
}


@pytest.mark.parametrize("key", HTTP_URLS)
@pytest.mark.parametrize("allow", [MISSING, False], ids=["key-missing", "key-false"])
def test_an_http_url_stops_the_gate_unless_plain_http_is_allowed(tmp_path, key, allow):
    path = sign_in_config(tmp_path, allow_plain_http=allow, **{key: HTTP_URLS[key]})
    with pytest.raises(ConfigError) as error:
        load_config(path)
    message = str(error.value)
    assert message.startswith(f"config: [sign_in]: {key!r} uses plain http")
    assert "allow_plain_http" in message
    assert "idp.example" not in message
    assert "gate.example" not in message


@pytest.mark.parametrize("value", ["true", 1, 0, "", ["true"]])
def test_a_plain_http_key_that_is_not_a_boolean_stops_the_gate(tmp_path, value):
    with pytest.raises(ConfigError, match=r"\[sign_in\]: 'allow_plain_http' must be"):
        load_config(sign_in_config(tmp_path, allow_plain_http=value))


def test_each_http_url_writes_one_warning_when_plain_http_is_allowed(tmp_path, caplog):
    path = sign_in_config(tmp_path, allow_plain_http=True, **HTTP_URLS)
    with caplog.at_level(logging.WARNING):
        log_plain_http(load_config(path).sign_in)
    assert [
        (record.reststroke_event, record.reststroke_field) for record in caplog.records
    ] == [("plain_http", key) for key in HTTP_URLS]


@pytest.mark.parametrize("allow", [MISSING, False, True])
def test_https_urls_start_with_or_without_the_key_and_write_no_warning(
    tmp_path, caplog, allow
):
    with caplog.at_level(logging.WARNING):
        config = load_config(sign_in_config(tmp_path, allow_plain_http=allow))
        log_plain_http(config.sign_in)
    assert caplog.records == []


def sign_in_example(text):
    """Return the ``[sign_in]`` table of a TOML example inside ``text``."""
    start = text.index("[sign_in]\n")
    end = min(
        text.index(stop, start) for stop in ("\n\n", "\n```") if stop in text[start:]
    )
    return text[start:end] + "\n"


DOCS = Path(__file__).parents[1] / "doc"


@pytest.mark.parametrize(
    "path",
    [
        None,
        DOCS / "how-to" / "gate-and-agent.md",
        DOCS / "how-to" / "sign-in-production.md",
        DOCS / "reference" / "gate-config.md",
    ],
    ids=["module-docstring", "gate-guide", "production-guide", "config-reference"],
)
def test_the_sign_in_example_of_the_docs_loads_as_written(tmp_path, path):
    text = config_module.__doc__ if path is None else path.read_text()
    table = sign_in_example(text)
    config_path = write_config(tmp_path)
    config_path.write_text(config_path.read_text() + table)
    assert load_config(config_path).sign_in is not None


@pytest.mark.parametrize(
    ("literal", "expected"),
    [("0.001", 0.001), ("5", 5.0), ("1e308", 1e308)],
    ids=["small", "integer", "largest-float-range"],
)
def test_a_finite_positive_time_limit_loads(tmp_path, literal, expected):
    path = write_config(tmp_path)
    path.write_text(f"time_limit = {literal}\n" + path.read_text())
    assert load_config(path).time_limit == expected


@pytest.mark.parametrize(
    "literal",
    ["nan", "1" + "0" * 309, "0", "true", '"5"'],
    ids=["not-finite", "310-digits", "zero", "bool", "text"],
)
def test_a_bad_time_limit_stops_the_gate(tmp_path, literal):
    path = write_config(tmp_path)
    path.write_text(f"time_limit = {literal}\n" + path.read_text())
    with pytest.raises(ConfigError, match="config: 'time_limit' must be a finite"):
        load_config(path)


def test_a_tool_server_limit_is_optional_and_belongs_to_its_table(tmp_path):
    path = write_config(tmp_path)
    (docs,) = load_config(path).servers
    assert docs.time_limit is None

    path.write_text(path.read_text() + "tool_time_limit = 7\n")
    config = load_config(path)

    assert [server.time_limit for server in config.servers] == [7.0]
    assert config.time_limit == 5.0


def test_a_bad_tool_time_limit_stops_the_gate(tmp_path):
    path = write_config(tmp_path)
    path.write_text(path.read_text() + "tool_time_limit = 0\n")
    with pytest.raises(
        ConfigError, match="server 'docs': 'tool_time_limit' must be a finite"
    ):
        load_config(path)


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("", "2025-11-25"),
        ('mcp_revision = "2026-07-28"\n', "2026-07-28"),
    ],
    ids=["no-key", "modern-revision"],
)
def test_a_tool_server_revision_is_2025_11_25_unless_its_table_says_otherwise(
    tmp_path, line, expected
):
    path = write_config(tmp_path)
    path.write_text(path.read_text() + line)
    (docs,) = load_config(path).servers
    assert docs.mcp_revision == expected


@pytest.mark.parametrize(
    "literal",
    [
        '"auto"',
        '"2026-07-28 "',
        "20260728",
    ],
    ids=["auto", "blank", "not-a-text"],
)
def test_a_bad_mcp_revision_stops_the_gate_and_names_the_server_and_the_key(
    tmp_path, literal
):
    path = write_config(tmp_path)
    path.write_text(path.read_text() + f"mcp_revision = {literal}\n")
    with pytest.raises(
        ConfigError,
        match=r"server 'docs': 'mcp_revision' must be one of "
        r'"2025-11-25" or "2026-07-28"',
    ):
        load_config(path)


def test_the_logging_table_is_read_as_a_dictionary_and_is_off_by_default(tmp_path):
    path = write_config(tmp_path)
    base = path.read_text()
    assert load_config(path).logging is None
    path.write_text(base + '[logging]\nversion = 1\nroot.level = "INFO"\n')
    assert load_config(path).logging == {"version": 1, "root": {"level": "INFO"}}


def test_a_logging_value_that_is_not_a_table_stops_the_gate(tmp_path):
    path = write_config(tmp_path)
    path.write_text('logging = "INFO"\n' + path.read_text())
    with pytest.raises(ConfigError, match="config: 'logging' must be a table"):
        load_config(path)


@pytest.mark.parametrize("name", ["key"])
def test_an_unknown_server_key_stops_the_gate_without_showing_its_value(tmp_path, name):
    path = write_config(tmp_path)
    path.write_text(path.read_text() + f'{name} = "secret-value"\n')
    with pytest.raises(ConfigError) as error:
        load_config(path)
    assert f"config: server 'docs': unknown table or key '{name}'" in str(error.value)
    assert "secret-value" not in str(error.value)


CREDENTIALS = "'url' must hold no user and no password"
NOT_ABSOLUTE = "'url' must be an absolute http or https URL with a host"


@pytest.mark.parametrize(
    ("url", "refusal"),
    [
        ("http://user:pw-9x@127.0.0.1:9001/mcp", CREDENTIALS),
        ("http://user@127.0.0.1:9001/mcp", CREDENTIALS),
        ("http://:pw-9x@127.0.0.1:9001/mcp", CREDENTIALS),
        ("http://u:pw-9x@[::1:9001/mcp", NOT_ABSOLUTE),
        ("u:pw-9x@127.0.0.1/mcp", NOT_ABSOLUTE),
    ],
    ids=[
        "user-and-password",
        "user-only",
        "password-only",
        "broken-ipv6",
        "no-scheme",
    ],
)
def test_a_tool_server_url_that_is_not_plain_or_holds_a_secret_stops_the_gate(
    tmp_path, url, refusal
):
    path = write_config(tmp_path)
    path.write_text(path.read_text().replace("http://127.0.0.1:9001/mcp", url, 1))
    with pytest.raises(ConfigError) as error:
        load_config(path)
    assert f"server 'docs': {refusal}" in str(error.value)
    assert "pw-9x" not in str(error.value)


def with_server_name(tmp_path, name):
    path = write_config(tmp_path)
    path.write_text(path.read_text().replace("[servers.docs]", f'[servers."{name}"]'))
    return path


@pytest.mark.parametrize(
    "name",
    ["", "d\u00e9j\u00e0", "x" * 127],
    ids=["empty", "non-ascii", "too-long"],
)
def test_a_server_name_that_mcp_does_not_allow_in_a_tool_name_stops_the_gate(
    tmp_path, name
):
    with pytest.raises(ConfigError, match=r"server '.*': the name must have 1 to 126"):
        load_config(with_server_name(tmp_path, name))


def test_a_server_name_of_126_characters_of_each_allowed_kind_starts_the_gate(
    tmp_path,
):
    name = ("aZ09_-." * 18)[:126]
    (server,) = load_config(with_server_name(tmp_path, name)).servers
    assert server.name == name
