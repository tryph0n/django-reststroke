"""The command that makes the key of a gate (#189).

It writes the key to a new file, so that the key does not show on the screen,
and prints only its hash, the form that reststroke keeps. See the developer
guide of the README and ADR-004, "The identity of the gate".
"""

import os
import secrets

from django.core.management.base import BaseCommand, CommandError, CommandParser

from reststroke.utils.keys import key_hash

# Python docs, secrets: "32 bytes (256 bits) of randomness is sufficient for
# the typical use-case expected for the secrets module".
KEY_BYTES = 32


class Command(BaseCommand):
    """Write a new random key to a new file and print its hash."""

    help = (
        "Write a new random key to FILE, which must not exist, readable only by "
        "its owner, and print its hash. Give FILE to the gate "
        "(reststroke_key_file) and add the hash to RESTSTROKE_GATE_KEY_HASHES."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        """Take the path of the new key file."""
        parser.add_argument("file")

    def handle(self, *args: object, **options: object) -> None:
        """Write the key, then print its hash; refuse a file that exists."""
        path = str(options["file"])
        key = secrets.token_urlsafe(KEY_BYTES)
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as error:
            raise CommandError(f"cannot create {path}: {error.strerror}") from None
        with os.fdopen(descriptor, "w") as file:
            file.write(key + "\n")
        self.stdout.write(key_hash(key))
