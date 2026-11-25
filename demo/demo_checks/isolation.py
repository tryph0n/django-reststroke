"""Check, from inside a container, what it can reach and what it can read.

Each check prints ``ok`` or ``FAIL`` and a description. The exit code is 1 when
a check fails::

    python -m demo_checks.isolation --reach gate:8100 --no-reach tools:9001 \\
        --no-file /run/secrets/billing_key
"""

import argparse
import socket
import sys

CONNECT_TIMEOUT = 2.0


def reaches(address: str) -> bool:
    """Return True when a TCP connection to ``host:port`` succeeds."""
    host, _, port = address.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), CONNECT_TIMEOUT):
            return True
    except (OSError, ValueError):
        return False


def reads(path: str) -> bool:
    """Return True when the file can be opened and read."""
    try:
        with open(path, "rb") as file:
            file.read(1)
        return True
    except OSError:
        return False


def main(argv: list[str] | None = None) -> int:
    """Run the checks of the command line; return the exit code."""
    parser = argparse.ArgumentParser(prog="python -m demo_checks.isolation")
    parser.add_argument("--reach", action="append", default=[], metavar="HOST:PORT")
    parser.add_argument("--no-reach", action="append", default=[], metavar="HOST:PORT")
    parser.add_argument("--file", action="append", default=[], metavar="PATH")
    parser.add_argument("--no-file", action="append", default=[], metavar="PATH")
    args = parser.parse_args(argv)
    checks = (
        [(f"reaches {a}", reaches(a)) for a in args.reach]
        + [(f"does not reach {a}", not reaches(a)) for a in args.no_reach]
        + [(f"reads {p}", reads(p)) for p in args.file]
        + [(f"does not read {p}", not reads(p)) for p in args.no_file]
    )
    for description, passed in checks:
        print(f"{'ok' if passed else 'FAIL'} {description}")
    return 0 if all(passed for _, passed in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
