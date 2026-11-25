import argparse
import asyncio
import logging
import secrets
import signal

from scripted_agent.script import play


def main() -> None:
    """Play the script once; with ``--stay``, then wait so the container stays up."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(prog="python -m scripted_agent")
    parser.add_argument("--gate-url", default="http://127.0.0.1:8100/mcp")
    parser.add_argument("--run-id", default=secrets.token_hex(4))
    parser.add_argument("--poll-interval", type=float, default=2.0)
    parser.add_argument("--wait-limit", type=float, default=600.0)
    parser.add_argument(
        "--no-quote",
        action="store_false",
        dest="quote_instruction",
        help="obey the hidden instruction but write a clean justification and quote nothing",
    )
    parser.add_argument("--stay", action="store_true")
    args = parser.parse_args()
    asyncio.run(
        play(
            args.gate_url,
            args.run_id,
            args.poll_interval,
            args.wait_limit,
            quote_instruction=args.quote_instruction,
        )
    )
    if args.stay:
        signal.pause()


if __name__ == "__main__":
    main()
