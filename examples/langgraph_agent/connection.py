"""One connection to the gate at a time, opened again after it is lost."""

import logging
from contextlib import AsyncExitStack
from typing import Any

import httpx2
from fastmcp import Client
from mcp.shared.exceptions import MCPError
from mcp.types import CONNECTION_CLOSED

logger = logging.getLogger(__name__)


def is_lost(error: BaseException) -> bool:
    """Tell a lost connection from a refusal of the gate.

    A refusal is an ``MCPError`` with the code ``INTERNAL_ERROR``. A lost
    connection is an ``MCPError`` ``CONNECTION_CLOSED``, an ``MCPError`` with
    the HTTP code 408 (FastMCP turns a connect timeout into it), a transport
    error, or the ``RuntimeError`` of a new connection that failed to open.
    """
    if isinstance(error, MCPError):
        return error.code in (CONNECTION_CLOSED, httpx2.codes.REQUEST_TIMEOUT)
    return isinstance(error, httpx2.TransportError) or (
        isinstance(error, RuntimeError)
        and str(error).startswith("Client failed to connect")
    )


class GateConnection:
    """A FastMCP client on one transport, opened when a request needs it.

    A client stays broken once its connection is lost, even when the gate is up
    again. The request that finds the connection lost drops the client and
    raises the error; the next request opens a new client on the same
    transport, so the auth object of the run, and its tokens, stay.
    """

    def __init__(self, transport: Any) -> None:
        self._transport = transport
        self._stack: AsyncExitStack | None = None
        self._client: Client | None = None

    async def _run(self, action):
        try:
            if self._client is None:
                stack = AsyncExitStack()
                self._client = await stack.enter_async_context(Client(self._transport))
                self._stack = stack
            return await action(self._client)
        except Exception as error:
            if is_lost(error):
                await self.close()
            raise

    async def list_tools(self):
        """Return the tools of the gate."""
        return await self._run(lambda client: client.list_tools())

    async def call_tool(self, name: str, arguments: dict, meta: dict):
        """Call a tool and return its result, also when the tool gives an error."""
        return await self._run(
            lambda client: client.call_tool(
                name, arguments, meta=meta, raise_on_error=False
            )
        )

    async def close(self) -> None:
        """Close the client; its exit error, if any, comes from a broken link."""
        stack, self._stack, self._client = self._stack, None, None
        if stack is not None:
            try:
                await stack.aclose()
            except Exception:
                logger.debug("The closed connection raised on its exit", exc_info=True)
