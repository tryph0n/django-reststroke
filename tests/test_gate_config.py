import pytest

from reststroke.gate.config import ConfigError, load_config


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


@pytest.mark.parametrize("owner", ["key_text", "gate_key_text"], ids=["tool", "gate"])
@pytest.mark.parametrize("text", [None, ""], ids=["missing", "empty"])
def test_a_missing_or_empty_key_file_stops_the_gate(tmp_path, owner, text):
    with pytest.raises(ConfigError):
        load_config(write_config(tmp_path, **{owner: text}))


def test_the_key_is_not_in_the_repr(tmp_path):
    config = load_config(write_config(tmp_path))
    assert "key-7f3a" not in repr(config)
    assert "gate-9c2e" not in repr(config)
    assert "key-7f3a" not in repr(config.servers[0])


@pytest.mark.parametrize("ending", ["", "\n", "\r\n"], ids=["none", "lf", "crlf"])
def test_the_key_has_no_final_line_ending(tmp_path, ending):
    config = load_config(write_config(tmp_path, key_text="key-7f3a" + ending))
    assert config.servers[0].key == "key-7f3a"


@pytest.mark.parametrize("name", ["docs.key", "gate.key"], ids=["tool", "gate"])
@pytest.mark.parametrize(
    "content",
    [
        b"secret-1\n\n",
        b"secret-1\r\r\n",
        b"secret\x002",
        b"secret 3",
        "secret-\u00e9".encode(),
        b"sec\tret",
        b"secret-\xff\xfe",
    ],
    ids=["two-lf", "cr-crlf", "nul", "space", "non-ascii", "tab", "not-utf-8"],
)
def test_a_bad_key_file_stops_the_gate_without_showing_the_key(tmp_path, name, content):
    path = write_config(tmp_path)
    (tmp_path / name).write_bytes(content)
    with pytest.raises(ConfigError) as error:
        load_config(path)
    assert "secret" not in str(error.value)
