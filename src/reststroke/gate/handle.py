"""The handle of a waiting call: sealed, so that only the gate makes or reads it (#528).

The gate keeps nothing for a waiting call. The handle carries what the come
back checks: the call id, a digest of the owner, a digest of the content and the
deadline. It is sealed with AES-256-GCM-SIV under a 32-byte secret that the
instances of the gate share, so the call id (a sequential integer) is hidden
and nobody without the secret makes or changes a handle.

Layout: one format byte, the 12-byte nonce, then the ciphertext with its tag,
in base64url with no padding. The format byte is the associated data. The
plaintext has fixed lengths (32 + 32 + 32 + 8 bytes), so each handle has 178
characters and its length tells nothing.
"""

import base64
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCMSIV

from reststroke.utils.fingerprint import canonical_digest

FORMAT = 1
NONCE_SIZE = 12
CALL_ID_SIZE = 32
DIGEST_SIZE = 32
SECRET_SIZE = 32
_PLAINTEXT_SIZE = CALL_ID_SIZE + 2 * DIGEST_SIZE + 8
_RAW_SIZE = 1 + NONCE_SIZE + _PLAINTEXT_SIZE + 16
_HANDLE_SIZE = (_RAW_SIZE * 4 + 2) // 3
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_LAST_SECOND = (datetime.max.replace(tzinfo=UTC) - _EPOCH) // timedelta(seconds=1)
_ALPHABET = re.compile(rf"[A-Za-z0-9_-]{{{_HANDLE_SIZE}}}")


@dataclass(frozen=True)
class OpenedHandle:
    """The four values of an opened handle."""

    call_id: str
    owner_digest: bytes
    content_digest: bytes
    deadline: datetime


def check_cipher() -> None:
    """Raise ``UnsupportedAlgorithm`` if the installed OpenSSL has no AES-GCM-SIV."""
    AESGCMSIV(bytes(SECRET_SIZE))


def content_digest(
    *, server: str, tool: str, arguments: object, requester: str
) -> bytes:
    """Return the digest of the content of a call: server, tool, arguments, requester."""
    return canonical_digest(
        {
            "arguments": arguments,
            "requester": requester,
            "server": server,
            "tool": tool,
        }
    )


def owner_digest(
    *, agent_key_hash: str, issuer: str | None = None, subject: str | None = None
) -> bytes:
    """Return the digest of the owner of a call.

    Key mode gives only the hash of the agent key; sign-in mode also gives
    ``issuer`` and ``subject``. The values go in a JSON list, so that
    (``a``, ``bc``) and (``ab``, ``c``) give two digests.
    """
    if issuer is None and subject is None:
        return canonical_digest({"owner": ["key", agent_key_hash]})
    return canonical_digest({"owner": ["sign_in", agent_key_hash, issuer, subject]})


def _cipher(secret: bytes) -> AESGCMSIV:
    if len(secret) != SECRET_SIZE:
        raise ValueError(f"The handle secret has {SECRET_SIZE} bytes")
    return AESGCMSIV(secret)


def now() -> datetime:
    """Return the time of the gate, aware, in UTC."""
    return datetime.now(UTC)


def is_past(deadline: datetime) -> bool:
    """Return whether the deadline is now or in the past, as reststroke counts it."""
    return deadline <= now()


def handle_deadline(deadline: datetime) -> datetime:
    """Return the deadline that a handle holds: UTC, rounded down to the second.

    This is the one rounding rule: ``seal`` stores this value, and the gate gives
    the agent the same value.

    Raises:
        ValueError: The deadline has no time zone, or is outside 1970-01-01 to
            9999-12-31 UTC.
    """
    if deadline.tzinfo is None:
        raise ValueError("The deadline needs a time zone")
    seconds = (deadline - _EPOCH) // timedelta(seconds=1)
    if not 0 <= seconds <= _LAST_SECOND:
        raise ValueError("The deadline is outside 1970-01-01 to 9999-12-31 UTC")
    return _EPOCH + timedelta(seconds=seconds)


def seal(
    secret: bytes,
    *,
    call_id: str,
    owner: bytes,
    content: bytes,
    deadline: datetime,
) -> str:
    """Make the handle of a call.

    Args:
        secret: The 32 bytes of the handle secret.
        call_id: The call id of reststroke, 1 to 32 UTF-8 bytes, no U+0000.
        owner: The 32-byte owner digest.
        content: The 32-byte content digest.
        deadline: An aware datetime from 1970-01-01 to 9999-12-31 UTC; it is
            rounded down to the second.

    Returns:
        The handle, 178 characters of base64url.

    Raises:
        ValueError: A value does not fit its fixed length or range.
    """
    raw_id = call_id.encode()
    if not 1 <= len(raw_id) <= CALL_ID_SIZE or b"\0" in raw_id:
        raise ValueError("The call id has 1 to 32 UTF-8 bytes and no U+0000")
    if len(owner) != DIGEST_SIZE or len(content) != DIGEST_SIZE:
        raise ValueError(f"A digest has {DIGEST_SIZE} bytes")
    seconds = (handle_deadline(deadline) - _EPOCH) // timedelta(seconds=1)
    plaintext = (
        raw_id.ljust(CALL_ID_SIZE, b"\0") + owner + content + seconds.to_bytes(8)
    )
    format_byte = bytes([FORMAT])
    nonce = os.urandom(NONCE_SIZE)
    sealed = _cipher(secret).encrypt(nonce, plaintext, format_byte)
    return base64.urlsafe_b64encode(format_byte + nonce + sealed).rstrip(b"=").decode()


def open_handle(secret: bytes, handle: object) -> OpenedHandle | None:
    """Return the values of a handle, or None ("unknown") for each failure."""
    if not isinstance(handle, str) or not _ALPHABET.fullmatch(handle):
        return None
    raw = base64.urlsafe_b64decode(handle + "==")
    if base64.urlsafe_b64encode(raw).rstrip(b"=").decode() != handle:
        return None
    if raw[0] != FORMAT:
        return None
    try:
        plaintext = _cipher(secret).decrypt(
            raw[1 : 1 + NONCE_SIZE], raw[1 + NONCE_SIZE :], raw[:1]
        )
    except InvalidTag:
        return None
    id_end = CALL_ID_SIZE
    owner_end = id_end + DIGEST_SIZE
    content_end = owner_end + DIGEST_SIZE
    return OpenedHandle(
        call_id=plaintext[:id_end].rstrip(b"\0").decode(),
        owner_digest=plaintext[id_end:owner_end],
        content_digest=plaintext[owner_end:content_end],
        deadline=_EPOCH + timedelta(seconds=int.from_bytes(plaintext[content_end:])),
    )
