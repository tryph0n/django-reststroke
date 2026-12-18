"""Check, from inside a container, what the egress proxy allows or refuses.

Each check sends a CONNECT to the proxy and prints ``ok`` or ``FAIL``; the exit
code is 1 when a check fails::

    python -m demo_checks.egress --proxy egress-proxy:3128 \\
        --allow api.anthropic.com:443 --deny example.com:443
"""

import argparse
import socket
import sys

TIMEOUT = 15.0


def connect_status(proxy: str, target: str) -> int | None:
    """Return the status code that the proxy gives to a CONNECT, else None."""
    host, _, port = proxy.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), TIMEOUT) as sock:
            sock.settimeout(TIMEOUT)
            sock.sendall(
                f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode()
            )
            line = sock.makefile("rb").readline().decode("latin-1")
        return int(line.split(" ")[1])
    except (OSError, ValueError, IndexError):
        return None


def main(argv: list[str] | None = None) -> int:
    """Run the checks of the command line; return the exit code."""
    parser = argparse.ArgumentParser(prog="python -m demo_checks.egress")
    parser.add_argument("--proxy", required=True, metavar="HOST:PORT")
    parser.add_argument("--allow", action="append", default=[], metavar="HOST:PORT")
    parser.add_argument("--deny", action="append", default=[], metavar="HOST:PORT")
    args = parser.parse_args(argv)
    checks = [
        (f"the proxy tunnels {t}", connect_status(args.proxy, t) == 200)
        for t in args.allow
    ] + [
        (f"the proxy refuses {t}", connect_status(args.proxy, t) == 403)
        for t in args.deny
    ]
    for description, passed in checks:
        print(f"{'ok' if passed else 'FAIL'} {description}")
    return 0 if all(passed for _, passed in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
