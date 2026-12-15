import json
import logging
from pathlib import Path

import pytest

from reststroke.gate.config import ConfigError, SignInConfig, load_config


def write_config(tmp_path, key_text="key-7f3a\n", gate_key_text="gate-9c2e\n"):
    for name, text in (("docs.key", key_text), ("gate.key", gate_key_text)):
        if text is not None:
            (tmp_path / name).write_text(text)
    path = tmp_path / "gate.toml"
    path.write_text(
        'reststroke_url = "http://127.0.0.1:8000/reststroke/"\n'
        'reststroke_key_file = "gate.key"\n'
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


@pytest.mark.parametrize("name", ["gate.toml", "gate.signin.toml"])
def test_a_demo_gate_config_has_only_known_names(tmp_path, name):
    text = (Path(__file__).parent.parent / "demo" / name).read_text()
    (tmp_path / "gate.key").write_text("gate-9c2e")
    (tmp_path / "billing.key").write_text("key-7f3a")
    text = text.replace("/run/secrets/gate_key", "gate.key")
    text = text.replace("/run/secrets/billing_key", "billing.key")
    path = tmp_path / name
    path.write_text(text)
    assert (load_config(path).sign_in is None) == (name == "gate.toml")


def test_https_urls_write_no_warning_and_an_http_url_writes_one(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        load_config(sign_in_config(tmp_path))
    assert caplog.records == []
    with caplog.at_level(logging.WARNING):
        load_config(sign_in_config(tmp_path, jwks_url="http://idp:8080/certs"))
    (record,) = caplog.records
    assert "jwks_url" in record.getMessage()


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
    ["nan", "inf", "-inf", "1" + "0" * 309, "0", "-1", "true", '"5"'],
    ids=["nan", "inf", "minus-inf", "310-digits", "zero", "negative", "bool", "text"],
)
def test_a_bad_time_limit_stops_the_gate(tmp_path, literal):
    path = write_config(tmp_path)
    path.write_text(f"time_limit = {literal}\n" + path.read_text())
    with pytest.raises(ConfigError, match="config: 'time_limit' must be a finite"):
        load_config(path)
