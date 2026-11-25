import pytest

from reststroke.gate.config import ConfigError, load_config


def write_config(tmp_path, key_text="key-7f3a\n", key_file="docs.key"):
    if key_text is not None:
        (tmp_path / "docs.key").write_text(key_text)
    path = tmp_path / "gate.toml"
    path.write_text(
        'reststroke_url = "http://127.0.0.1:8000/reststroke/"\n'
        "[servers.docs]\n"
        'url = "http://127.0.0.1:9001/mcp"\n'
        f'key_file = "{key_file}"\n'
    )
    return path


def test_the_key_comes_from_its_file(tmp_path):
    config = load_config(write_config(tmp_path))
    assert config.reststroke_url == "http://127.0.0.1:8000/reststroke/"
    assert config.time_limit == 5.0
    assert (config.host, config.port) == ("127.0.0.1", 8100)
    (server,) = config.servers
    assert (server.name, server.url) == ("docs", "http://127.0.0.1:9001/mcp")
    assert server.key == "key-7f3a"


@pytest.mark.parametrize("key_text", [None, ""], ids=["missing", "empty"])
def test_a_missing_or_empty_key_file_stops_the_gate(tmp_path, key_text):
    with pytest.raises(ConfigError):
        load_config(write_config(tmp_path, key_text=key_text))


def test_the_key_is_not_in_the_repr(tmp_path):
    config = load_config(write_config(tmp_path))
    assert "key-7f3a" not in repr(config)
    assert "key-7f3a" not in repr(config.servers[0])


@pytest.mark.parametrize("ending", ["", "\n", "\r\n"], ids=["none", "lf", "crlf"])
def test_the_key_has_no_final_line_ending(tmp_path, ending):
    config = load_config(write_config(tmp_path, key_text="key-7f3a" + ending))
    assert config.servers[0].key == "key-7f3a"
