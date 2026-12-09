import logging
import sys

import fastmcp
from fastmcp import FastMCP
from gate_helpers import AGENT_AUTH, initialize_message, make_config
from starlette.testclient import TestClient
from test_gate_config import sign_in_config, write_config

from reststroke.gate.__main__ import main
from reststroke.gate.agent_key import http_middleware
from reststroke.gate.server import build_gate, host_check_options

MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}
# A tool list in the 2026-07-28 form needs no session, so it reaches the tool
# servers in one request when the check lets it pass.
MODERN = {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/list"}
TOOL_LIST = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "tools/list",
    "params": {
        "_meta": {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "probe", "version": "1"},
            "io.modelcontextprotocol/clientCapabilities": {},
        }
    },
}


def post(config, message, host, origin=None, headers=None, auth=AGENT_AUTH):
    """Send one MCP request to the HTTP app that the start builds; return the answer."""
    headers = {**MCP_HEADERS, **auth, **(headers or {}), "Host": host}
    if origin is not None:
        headers["Origin"] = origin
    app = build_gate(config).http_app(
        **host_check_options(config), middleware=http_middleware(config)
    )
    with TestClient(app) as client:
        return client.post("/mcp", json=message, headers=headers)


def reached_nothing(stub, docs, web):
    return not stub.requests and not stub.reports and not docs.methods + web.methods


def test_a_host_that_the_config_does_not_list_gets_421(stub, docs, web):
    config = make_config(stub.url, docs, web, allowed_hosts=("gate",))

    answer = post(config, initialize_message("2025-11-25"), "other:8100")

    assert answer.status_code == 421


def test_an_allowed_host_reaches_the_tool_servers(stub, docs, web):
    config = make_config(stub.url, docs, web)

    answer = post(config, TOOL_LIST, "127.0.0.1:8100", headers=MODERN)

    assert answer.status_code == 200
    assert "tools/list" in docs.methods
    assert stub.reports


def test_a_host_that_is_not_allowed_reaches_no_session_and_no_server(stub, docs, web):
    config = make_config(stub.url, docs, web)

    answer = post(config, TOOL_LIST, "evil.example", headers=MODERN)

    assert answer.status_code == 421
    assert reached_nothing(stub, docs, web)


def test_an_origin_that_is_not_allowed_gets_403_and_reaches_nothing(stub, docs, web):
    config = make_config(stub.url, docs, web, allowed_hosts=("gate",))

    answer = post(
        config,
        TOOL_LIST,
        "gate:8100",
        origin="http://evil.example",
        headers=MODERN,
    )

    assert answer.status_code == 403
    assert reached_nothing(stub, docs, web)


def test_a_request_with_no_origin_passes(stub, docs, web):
    config = make_config(stub.url, docs, web, allowed_hosts=("gate",))

    answer = post(config, initialize_message("2025-11-25"), "gate:8100")

    assert answer.status_code == 200
    assert "reststroke-gate" in answer.text


def test_no_environment_setting_widens_the_check(stub, docs, web, monkeypatch):
    # FastMCP reads the variables FASTMCP_HTTP_HOST_ORIGIN_PROTECTION,
    # FASTMCP_HTTP_ALLOWED_HOSTS and FASTMCP_HTTP_ALLOWED_ORIGINS into these
    # settings once, at import.
    monkeypatch.setattr(fastmcp.settings, "http_host_origin_protection", False)
    monkeypatch.setattr(fastmcp.settings, "http_allowed_hosts", ["*"])
    monkeypatch.setattr(fastmcp.settings, "http_allowed_origins", ["*"])
    config = make_config(stub.url, docs, web)
    message = initialize_message("2025-11-25")

    evil_host = post(config, message, "evil.example")
    evil_origin = post(config, message, "127.0.0.1:8100", origin="http://evil.example")

    assert evil_host.status_code == 421
    assert evil_origin.status_code == 403


def test_the_start_passes_the_check_to_fastmcp(tmp_path, monkeypatch):
    path = write_config(tmp_path)
    path.write_text('allowed_hosts = ["gate"]\n' + path.read_text())
    monkeypatch.setattr(sys, "argv", ["reststroke.gate", str(path)])
    runs = []
    monkeypatch.setattr(FastMCP, "run", lambda self, **kwargs: runs.append(kwargs))

    main()

    (kwargs,) = runs
    assert kwargs["host_origin_protection"] is True
    assert kwargs["allowed_hosts"] == ["gate"]
    assert kwargs["allowed_origins"] == []


def test_the_start_line_names_the_mode(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(FastMCP, "run", lambda self, **kwargs: None)
    for make_path, text in (
        (write_config, "in key mode"),
        (sign_in_config, "in sign-in mode"),
    ):
        path = make_path(tmp_path)
        monkeypatch.setattr(sys, "argv", ["reststroke.gate", str(path)])
        caplog.clear()
        with caplog.at_level(logging.INFO, logger="reststroke.gate.__main__"):
            main()
        assert text in caplog.text
