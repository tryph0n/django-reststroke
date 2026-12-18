"""An HTTP proxy that tunnels a CONNECT to the hosts of one allow list.

The real mode (``compose.real.yaml``) gives each LangGraph agent a route to the
model provider through this proxy and to nothing else, so an agent that obeys an
injected instruction cannot send data out with no call through the gate. The
proxy parses only the request line and the headers of a CONNECT; it copies the
bytes of the tunnel without parsing them, and they stay encrypted between the
agent and the provider.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

# The one place of the allow list: the entries of ``host:port``, in lower case,
# matched whole. The model of another provider adds its entry here.
ALLOWED = frozenset({"api.anthropic.com:443"})

MAX_LINE = 2048
MAX_HEADERS = 64
HEADER_TIMEOUT = 10.0
CONNECT_TIMEOUT = 10.0
IDLE_TIMEOUT = 600.0
MAX_CONNECTIONS = 64

Connect = Callable[
    [str, int], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]
]


def target_of(request_line: str) -> str | None:
    """Return the allowed ``host:port`` of a CONNECT request line, else None.

    The target is compared whole, in lower case, with ``ALLOWED``: a longer
    host (``api.anthropic.com.example.net``), a user part, another port or a
    method other than CONNECT gives None.
    """
    parts = request_line.split(" ")
    if len(parts) != 3 or parts[0] != "CONNECT" or not parts[2].startswith("HTTP/1."):
        return None
    target = parts[1].lower()
    return target if target in ALLOWED else None


async def read_head(reader: asyncio.StreamReader) -> str | None:
    """Read the request line and drop the headers.

    Return the request line, an empty string when the client sent nothing, or
    None when the head is too big or cut.
    """
    try:
        line = await reader.readline()
        if not line:
            return ""
        if len(line) > MAX_LINE or not line.endswith(b"\n"):
            return None
        # The blank line that ends the head is read too, so it takes one more.
        for _ in range(MAX_HEADERS + 1):
            header = await reader.readline()
            if len(header) > MAX_LINE:
                return None
            if header in (b"\r\n", b"\n"):
                return line.decode("latin-1").rstrip("\r\n")
    except ValueError:
        # A line longer than the limit of the stream.
        return None
    return None


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Copy bytes until the end of the stream or an idle timeout."""
    try:
        while data := await asyncio.wait_for(reader.read(65536), IDLE_TIMEOUT):
            writer.write(data)
            await writer.drain()
    except (OSError, TimeoutError):
        pass
    finally:
        writer.close()


async def refuse(writer: asyncio.StreamWriter, status: str) -> None:
    """Answer ``status`` and close."""
    writer.write(
        f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()
    )
    try:
        await writer.drain()
    except OSError:
        pass
    writer.close()


def handler(connect: Connect = asyncio.open_connection):
    """Return the connection handler of the proxy; ``connect`` opens the upstream."""
    slots = asyncio.Semaphore(MAX_CONNECTIONS)

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        if slots.locked():
            # The client may see a reset in place of the 503: its bytes stay
            # unread when the proxy closes.
            logger.warning("refused: %d connections are open", MAX_CONNECTIONS)
            await refuse(writer, "503 Service Unavailable")
            return
        async with slots:
            try:
                line = await asyncio.wait_for(read_head(reader), HEADER_TIMEOUT)
            except TimeoutError:
                logger.warning("refused: no complete head in %s s", HEADER_TIMEOUT)
                writer.close()
                return
            except OSError:
                writer.close()
                return
            if line == "":
                writer.close()
                return
            target = target_of(line) if line is not None else None
            if target is None:
                logger.warning("refused %r", (line or "")[:100])
                await refuse(writer, "403 Forbidden")
                return
            host, _, port = target.rpartition(":")
            try:
                upstream = await asyncio.wait_for(
                    connect(host, int(port)), CONNECT_TIMEOUT
                )
            except (OSError, TimeoutError):
                await refuse(writer, "502 Bad Gateway")
                return
            writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            await writer.drain()
            up_reader, up_writer = upstream
            await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))

    return handle


async def serve(host: str, port: int, connect: Connect = asyncio.open_connection):
    """Serve until cancelled."""
    server = await asyncio.start_server(
        handler(connect), host, port, limit=MAX_LINE * 2
    )
    async with server:
        await server.serve_forever()
