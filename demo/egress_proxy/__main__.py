"""Run the egress proxy: ``python -m egress_proxy --host 0.0.0.0 --port 3128``."""

import argparse
import asyncio
import logging

from egress_proxy.proxy import ALLOWED, serve


def main() -> None:
    """Parse the command line and serve."""
    parser = argparse.ArgumentParser(prog="python -m egress_proxy")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3128)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    logging.getLogger(__name__).info("allowed: %s", ", ".join(sorted(ALLOWED)))
    asyncio.run(serve(args.host, args.port))


if __name__ == "__main__":
    main()
