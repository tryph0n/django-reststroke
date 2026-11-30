"""Hash of a key, the only form of a key that reststroke keeps.

A copy of the hash gives no key that works. A key of 32 random bytes needs no
salt and no slow hash (ADR-004, "The identity of the gate").
"""

import hashlib


def key_hash(key: str) -> str:
    """Return the SHA-256 hash of ``key`` (UTF-8), in lowercase hexadecimal."""
    return hashlib.sha256(key.encode()).hexdigest()
