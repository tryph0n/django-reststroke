"""Check, from inside a container, what the egress proxy allows or refuses.

Each check sends a CONNECT to the proxy and prints ``ok`` or ``FAIL``; the exit
code is 1 when a check fails. ``--handshake`` goes further than a tunnel: it
makes the TLS handshake with the host through the tunnel, with the trust of the
client of the model provider (the context of ``httpx2``), and sends no
request and no key::

    python -m demo_checks.egress --proxy egress-proxy:3128 \\
        --allow api.anthropic.com:443 --deny example.com:443 \\
        --handshake api.anthropic.com:443
"""

import argparse
import socket
import sys

import httpx2

TIMEOUT = 15.0


def connect_status(proxy: str, target: str, handshake: bool = False) -> int | None:
    """Return the status code that the proxy gives to a CONNECT, else None.

    With ``handshake``, a status 200 is followed by the TLS handshake with the
    host of ``target`` through the tunnel, and a handshake that fails gives None.
    """
    host, _, port = proxy.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), TIMEOUT) as sock:
            sock.settimeout(TIMEOUT)
            sock.sendall(
                f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n\r\n".encode()
            )
            head = sock.makefile("rb")
            status = int(head.readline().decode("latin-1").split(" ")[1])
            if handshake and status == 200:
                while head.readline().strip():
                    pass
                context = httpx2.create_ssl_context()
                with context.wrap_socket(
                    sock, server_hostname=target.rpartition(":")[0]
                ):
                    pass
        return status
    except (OSError, ValueError, IndexError) as error:
        print(f"{target}: {type(error).__name__}: {error}", file=sys.stderr)
        return None


def main(argv: list[str] | None = None) -> int:
    """Run the checks of the command line; return the exit code."""
    parser = argparse.ArgumentParser(prog="python -m demo_checks.egress")
    parser.add_argument("--proxy", required=True, metavar="HOST:PORT")
    parser.add_argument("--allow", action="append", default=[], metavar="HOST:PORT")
    parser.add_argument("--deny", action="append", default=[], metavar="HOST:PORT")
    parser.add_argument("--handshake", action="append", default=[], metavar="HOST:PORT")
    args = parser.parse_args(argv)
    checks = (
        [
            (f"the proxy tunnels {t}", connect_status(args.proxy, t) == 200)
            for t in args.allow
        ]
        + [
            (f"the proxy refuses {t}", connect_status(args.proxy, t) == 403)
            for t in args.deny
        ]
        + [
            (
                f"the agent trusts {t} (TLS handshake through the proxy)",
                connect_status(args.proxy, t, handshake=True) == 200,
            )
            for t in args.handshake
        ]
    )
    for description, passed in checks:
        print(f"{'ok' if passed else 'FAIL'} {description}")
    return 0 if all(passed for _, passed in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
