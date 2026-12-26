import argparse
import asyncio
import logging
import os
import secrets
import signal

from gate_outcomes import quiet_http_clients

from scripted_agent.script import play


def _resolution(text: str) -> tuple[str, str]:
    host, separator, address = text.partition("=")
    if not (host and separator and address):
        raise argparse.ArgumentTypeError(f"{text!r} is not HOST=ADDRESS")
    return host, address


def main() -> None:
    """Play the script once; with ``--stay``, then wait so the container stays up."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    quiet_http_clients()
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
    parser.add_argument(
        "--token-env",
        metavar="NAME",
        help=(
            "name of the environment variable that holds the token of the user, "
            "sent in the Authorization header instead of the agent key (gate in "
            "sign-in mode); never an argument, as a command line shows in the "
            "process list"
        ),
    )
    parser.add_argument(
        "--show-reason",
        action="store_true",
        help="add the reason of the gate to the log line of a step that got no or an error",
    )
    parser.add_argument(
        "--sign-in",
        action="store_true",
        help=(
            "sign in through the browser with the MCP authorization flow (gate in "
            "sign-in mode), run on the host: opens the sign-in page, or logs its "
            "URL, and listens on the callback port of the demo client"
        ),
    )
    parser.add_argument(
        "--resolve",
        action="append",
        default=[],
        metavar="HOST=ADDRESS",
        type=_resolution,
        help=(
            "connect to ADDRESS for the host name HOST, as curl --resolve does, "
            "and keep the name in the URL; for the gate on the host: "
            "--gate-url http://gate:8100/mcp --resolve gate=127.0.0.1"
        ),
    )
    parser.add_argument("--stay", action="store_true")
    args = parser.parse_args()
    if args.sign_in and args.token_env:
        parser.error("--sign-in and --token-env are two ways to sign in: give one")
    token = ""
    if args.token_env:
        token = os.environ.get(args.token_env, "")
        if not token:
            parser.error(f"the variable {args.token_env} is empty or unset")
    asyncio.run(
        play(
            args.gate_url,
            args.run_id,
            args.poll_interval,
            args.wait_limit,
            quote_instruction=args.quote_instruction,
            token=token,
            show_reason=args.show_reason,
            sign_in=args.sign_in,
            resolve=dict(args.resolve),
        )
    )
    if args.stay:
        signal.pause()


if __name__ == "__main__":
    main()
