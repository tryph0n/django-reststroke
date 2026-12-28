import argparse
import logging
import os
from pathlib import Path

from demo_language import language_or_exit
from psycopg.conninfo import make_conninfo

from demo_tools import DB_ROLE
from demo_tools.server import build_server
from reststroke.gate.config import ConfigError, read_key


def main() -> None:
    """Start the tool server; the key comes from the file in DEMO_TOOLS_KEY_FILE."""
    logging.basicConfig(level=logging.INFO)
    language_or_exit()
    parser = argparse.ArgumentParser(prog="python -m demo_tools")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9001)
    args = parser.parse_args()
    try:
        key = read_key(Path(os.environ["DEMO_TOOLS_KEY_FILE"]))
    except KeyError:
        raise SystemExit(
            "demo tools not started: DEMO_TOOLS_KEY_FILE is not set"
        ) from None
    except ConfigError as error:
        raise SystemExit(f"demo tools not started: {error}") from None
    conninfo = make_conninfo(
        host=os.environ.get("POSTGRES_HOST") or "localhost",
        dbname=os.environ.get("POSTGRES_DB") or "reststroke",
        user=DB_ROLE,
        password=os.environ.get("DEMO_TOOLS_DB_PASSWORD") or "",
    )
    build_server(key, conninfo).run(
        transport="http", show_banner=False, host=args.host, port=args.port
    )


if __name__ == "__main__":
    main()
