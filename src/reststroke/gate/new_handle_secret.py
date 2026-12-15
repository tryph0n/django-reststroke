"""The command that makes the handle secret of a gate (#527).

Run ``python -m reststroke.gate.new_handle_secret <file>`` where the gate runs.
It needs no Django settings. It writes 32 random bytes to a new file, in the
form that ``handle_secret_file`` reads (see ``reststroke.gate.config``), readable
only by its owner, and prints nothing: the secret goes to no one else. It refuses
a file that exists, so that a mistake does not replace a secret in use.
"""

import base64
import os
import secrets
import sys

from reststroke.gate.config import HANDLE_SECRET_PREFIX
from reststroke.gate.handle import SECRET_SIZE


def main() -> None:
    """Write a new handle secret to the file named on the command line."""
    if len(sys.argv) != 2:
        sys.exit("usage: python -m reststroke.gate.new_handle_secret <file>")
    path = sys.argv[1]
    body = base64.urlsafe_b64encode(secrets.token_bytes(SECRET_SIZE))
    text = HANDLE_SECRET_PREFIX + body.decode().rstrip("=") + "\n"
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError as error:
        sys.exit(f"cannot create {path}: {error.strerror}")
    with os.fdopen(descriptor, "w") as file:
        file.write(text)


if __name__ == "__main__":
    main()
