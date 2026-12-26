import asyncio

import pytest
from demo_checks.egress import main as egress_check
from demo_tls import server_context_and_authority
from egress_proxy import proxy


class Upstream:
    """An echo server that stands for the provider; records each connection."""

    def __init__(self):
        self.calls = []

    async def connect(self, host, port):
        self.calls.append((host, port))
        return await asyncio.open_connection("127.0.0.1", self.port)

    async def echo(self, reader, writer):
        writer.write(await reader.read(100))
        await writer.drain()
        writer.close()


async def exchange(proxy_port, payload):
    reader, writer = await asyncio.open_connection("127.0.0.1", proxy_port)
    writer.write(payload)
    await writer.drain()
    data = await asyncio.wait_for(reader.read(-1), 5)
    writer.close()
    return data


async def with_proxy(scenario, tls=None):
    upstream = Upstream()
    echo = await asyncio.start_server(upstream.echo, "127.0.0.1", 0, ssl=tls)
    upstream.port = echo.sockets[0].getsockname()[1]
    server = await asyncio.start_server(
        proxy.handler(upstream.connect), "127.0.0.1", 0, limit=proxy.MAX_LINE * 2
    )
    async with echo, server:
        return await scenario(server.sockets[0].getsockname()[1], upstream)


def request(target, method="CONNECT"):
    return f"{method} {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode()


ALLOWED_LINE = "CONNECT api.anthropic.com:443 HTTP/1.1\r\n"
HEAD_ROOM = proxy.MAX_LINE - len("CONNECT api.anthropic.com:443 HTTP/1.\r\n")


def head(line=ALLOWED_LINE, headers=b""):
    return line.encode() + headers + b"\r\n"


@pytest.mark.parametrize(
    "payload",
    [
        head(),
        head("CONNECT API.Anthropic.COM:443 HTTP/1.1\r\n"),
        head("CONNECT api.anthropic.com:443 HTTP/1." + "1" * HEAD_ROOM + "\r\n"),
        head(headers=b"X: " + b"a" * (proxy.MAX_LINE - 5) + b"\r\n"),
        head(headers=b"X: 1\r\n" * proxy.MAX_HEADERS),
    ],
    ids=[
        "plain",
        "mixed-case",
        "request-line-at-the-limit",
        "header-at-the-limit",
        "headers-at-the-limit",
    ],
)
def test_an_allowed_connect_opens_a_tunnel_to_the_upstream(payload):
    async def scenario(port, upstream):
        data = await exchange(port, payload + b"ping")
        return data, upstream.calls

    data, calls = asyncio.run(with_proxy(scenario))

    assert data == b"HTTP/1.1 200 Connection established\r\n\r\nping"
    assert calls == [("api.anthropic.com", 443)]


@pytest.mark.parametrize(
    "payload",
    [
        request("example.com:443"),
        request("api.anthropic.com:80"),
        request("api.anthropic.com.example.net:443"),
        request("evil.example@api.anthropic.com:443"),
        request("api.anthropic.com:443", method="GET"),
        b"CONNECT api.anthropic.com:443\r\n\r\n",
        head("CONNECT api.anthropic.com:443 HTTP/2\r\n"),
        head("CONNECT api.anthropic.com:443 HTTP/1." + "1" * (HEAD_ROOM + 1) + "\r\n"),
        head(headers=b"X: " + b"a" * (proxy.MAX_LINE - 4) + b"\r\n"),
        head(headers=b"X: " + b"a" * (proxy.MAX_LINE * 2) + b"\r\n"),
        head(
            "CONNECT api.anthropic.com:443 HTTP/1."
            + "1" * (proxy.MAX_LINE * 2)
            + "\r\n"
        ),
        head(headers=b"X: 1\r\n" * (proxy.MAX_HEADERS + 1)),
    ],
    ids=[
        "other-host",
        "other-port",
        "longer-host",
        "user-part",
        "other-method",
        "no-version",
        "other-version",
        "request-line-over-the-limit",
        "header-over-the-limit",
        "header-over-the-stream-limit",
        "request-line-over-the-stream-limit",
        "too-many-headers",
    ],
)
def test_a_request_outside_the_allow_list_or_the_bounds_gets_403_and_no_upstream(
    payload, caplog
):
    async def scenario(port, upstream):
        return await exchange(port, payload), upstream.calls

    data, calls = asyncio.run(with_proxy(scenario))

    assert data.startswith(b"HTTP/1.1 403 Forbidden")
    assert calls == []
    assert "refused" in caplog.text


def test_a_client_that_sends_nothing_is_closed_with_no_answer_and_no_warning(caplog):
    async def scenario(port, upstream):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write_eof()
        data = await asyncio.wait_for(reader.read(-1), 5)
        writer.close()
        return data, upstream.calls

    data, calls = asyncio.run(with_proxy(scenario))

    assert (data, calls, caplog.text) == (b"", [], "")


def test_a_head_that_stalls_is_closed_and_logged(monkeypatch, caplog):
    monkeypatch.setattr(proxy, "HEADER_TIMEOUT", 0.1)

    async def scenario(port, upstream):
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(b"CONNECT api.anthropic.com")
        data = await asyncio.wait_for(reader.read(-1), 5)
        writer.close()
        return data

    assert asyncio.run(with_proxy(scenario)) == b""
    assert "no complete head" in caplog.text


def test_a_connection_over_the_cap_is_logged(monkeypatch, caplog):
    monkeypatch.setattr(proxy, "MAX_CONNECTIONS", 1)

    async def scenario(port, upstream):
        _, holder = await asyncio.open_connection("127.0.0.1", port)
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        writer.write(request("api.anthropic.com:443"))
        try:
            await asyncio.wait_for(reader.read(-1), 5)
        except ConnectionError:
            pass
        holder.close()
        writer.close()
        return upstream.calls

    assert asyncio.run(with_proxy(scenario)) == []
    assert "1 connections are open" in caplog.text


def test_an_unreachable_upstream_gives_502():
    async def refuse_connection(host, port):
        raise ConnectionRefusedError

    async def scenario():
        server = await asyncio.start_server(
            proxy.handler(refuse_connection), "127.0.0.1", 0
        )
        async with server:
            port = server.sockets[0].getsockname()[1]
            return await exchange(port, request("api.anthropic.com:443"))

    assert asyncio.run(scenario()).startswith(b"HTTP/1.1 502")


def test_the_check_module_reads_the_status_of_the_proxy(capsys):
    async def scenario(port, upstream):
        address = f"127.0.0.1:{port}"
        good = await asyncio.to_thread(
            egress_check,
            [
                "--proxy",
                address,
                "--allow",
                "api.anthropic.com:443",
                "--deny",
                "example.com:443",
            ],
        )
        wrong = await asyncio.to_thread(
            egress_check, ["--proxy", address, "--allow", "example.com:443"]
        )
        return good, wrong

    good, wrong = asyncio.run(with_proxy(scenario))

    assert (good, wrong) == (0, 1)
    assert "FAIL the proxy tunnels example.com:443" in capsys.readouterr().out


def test_a_closed_proxy_fails_the_check(closed_port):
    port = closed_port()

    assert egress_check(["--proxy", f"127.0.0.1:{port}", "--deny", "x:1"]) == 1


@pytest.mark.parametrize(
    ("trusted", "code", "line"),
    [
        (True, 0, "ok the agent trusts api.anthropic.com:443"),
        (False, 1, "FAIL the agent trusts api.anthropic.com:443"),
    ],
    ids=["authority-trusted", "authority-unknown"],
)
def test_the_handshake_check_fails_when_the_agent_does_not_trust_the_host(
    tmp_path, monkeypatch, capsys, trusted, code, line
):
    tls, authority = server_context_and_authority("api.anthropic.com", tmp_path)
    if not trusted:
        (tmp_path / "other").mkdir()
        _, authority = server_context_and_authority("x.example", tmp_path / "other")
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    monkeypatch.setenv("SSL_CERT_FILE", str(authority))

    async def scenario(port, upstream):
        return await asyncio.to_thread(
            egress_check,
            [
                "--proxy",
                f"127.0.0.1:{port}",
                "--handshake",
                "api.anthropic.com:443",
            ],
        )

    assert asyncio.run(with_proxy(scenario, tls)) == code
    output = capsys.readouterr()
    assert line in output.out
    assert ("CERTIFICATE_VERIFY_FAILED" in output.err) is not trusted
