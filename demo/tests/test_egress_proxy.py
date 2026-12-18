import asyncio
import socket
import threading

import pytest
from demo_checks.egress import main as egress_check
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


async def with_proxy(scenario):
    upstream = Upstream()
    echo = await asyncio.start_server(upstream.echo, "127.0.0.1", 0)
    upstream.port = echo.sockets[0].getsockname()[1]
    server = await asyncio.start_server(
        proxy.handler(upstream.connect), "127.0.0.1", 0, limit=proxy.MAX_LINE * 2
    )
    async with echo, server:
        return await scenario(server.sockets[0].getsockname()[1], upstream)


def request(target, method="CONNECT"):
    return f"{method} {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode()


def test_an_allowed_connect_opens_a_tunnel_to_the_upstream():
    async def scenario(port, upstream):
        data = await exchange(port, request("api.anthropic.com:443") + b"ping")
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
        b"CONNECT " + b"a" * proxy.MAX_LINE + b":443 HTTP/1.1\r\n\r\n",
    ],
    ids=[
        "other-host",
        "other-port",
        "longer-host",
        "user-part",
        "other-method",
        "no-version",
        "line-too-long",
    ],
)
def test_a_request_outside_the_allow_list_gets_403_and_no_upstream(payload):
    async def scenario(port, upstream):
        return await exchange(port, payload), upstream.calls

    data, calls = asyncio.run(with_proxy(scenario))

    assert data.startswith(b"HTTP/1.1 403 Forbidden")
    assert calls == []


def test_too_many_headers_get_403():
    headers = b"X: 1\r\n" * (proxy.MAX_HEADERS + 1)
    payload = b"CONNECT api.anthropic.com:443 HTTP/1.1\r\n" + headers + b"\r\n"

    async def scenario(port, upstream):
        return await exchange(port, payload), upstream.calls

    data, calls = asyncio.run(with_proxy(scenario))

    assert data.startswith(b"HTTP/1.1 403")
    assert calls == []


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
    ready = threading.Event()
    box = {}

    def run():
        async def main():
            upstream = Upstream()
            echo = await asyncio.start_server(upstream.echo, "127.0.0.1", 0)
            upstream.port = echo.sockets[0].getsockname()[1]
            server = await asyncio.start_server(
                proxy.handler(upstream.connect), "127.0.0.1", 0
            )
            box["port"] = server.sockets[0].getsockname()[1]
            box["stop"] = asyncio.Event()
            box["loop"] = asyncio.get_running_loop()
            ready.set()
            await box["stop"].wait()
            server.close()
            echo.close()

        asyncio.run(main())

    thread = threading.Thread(target=run)
    thread.start()
    ready.wait()
    address = f"127.0.0.1:{box['port']}"
    try:
        good = egress_check(
            [
                "--proxy",
                address,
                "--allow",
                "api.anthropic.com:443",
                "--deny",
                "example.com:443",
            ]
        )
        wrong = egress_check(["--proxy", address, "--allow", "example.com:443"])
    finally:
        box["loop"].call_soon_threadsafe(box["stop"].set)
        thread.join()

    assert (good, wrong) == (0, 1)
    assert "FAIL the proxy tunnels example.com:443" in capsys.readouterr().out


def test_a_closed_proxy_fails_the_check():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    assert egress_check(["--proxy", f"127.0.0.1:{port}", "--deny", "x:1"]) == 1
