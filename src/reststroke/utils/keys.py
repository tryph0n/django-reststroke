"""The keys of the gates and of the agents, and their hash.

The hash is the only form of a key that reststroke keeps. A copy of the hash
gives no key that works. A key of 32 random bytes needs no salt and no slow
hash (ADR-004, "The identity of the gate").
"""

import hashlib
import secrets

# Python docs, secrets: "32 bytes (256 bits) of randomness is sufficient for
# the typical use-case expected for the secrets module".
KEY_BYTES = 32


def make_key() -> str:
    """Return a new random key of ``KEY_BYTES`` bytes, as URL-safe text."""
    return secrets.token_urlsafe(KEY_BYTES)


def key_hash(key: str) -> str:
    """Return the SHA-256 hash of ``key`` (UTF-8), in lowercase hexadecimal."""
    return hashlib.sha256(key.encode()).hexdigest()
