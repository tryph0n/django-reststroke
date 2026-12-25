"""A tool server with one tool: add a line to a file.

The gate reaches it with the key of ``--key-file``, and the server refuses each
request without it. The line in the file is the effect that a reader sees after
a person accepts the call.
"""

import argparse
import logging
from pathlib import Path

from fastmcp import FastMCP
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier


def build_server(key: str, output: Path) -> FastMCP:
    """Return the tool server, which refuses each request without ``key``.

    ``StaticTokenVerifier`` is enough for one machine. FastMCP advises against
    it in production.
    """
    auth = StaticTokenVerifier({key: {"client_id": "gate", "scopes": []}})
    server = FastMCP("notes", auth=auth)

    @server.tool
    def append_line(line: str) -> str:
        """Add a line to the notes file."""
        with output.open("a") as notes:
            notes.write(line + "\n")
        return f"Line added to {output.name}: {line}"

    return server


def main() -> None:
    """Serve the tool over HTTP on this machine."""
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(prog="python tool_server.py")
    parser.add_argument("--key-file", type=Path, default=Path("tool.key"))
    parser.add_argument("--output", type=Path, default=Path("notes.txt"))
    parser.add_argument("--port", type=int, default=9001)
    options = parser.parse_args()
    server = build_server(options.key_file.read_text().strip(), options.output)
    server.run(transport="http", show_banner=False, host="127.0.0.1", port=options.port)


if __name__ == "__main__":
    main()
