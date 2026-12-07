"""A password hash for the one account that signs in with a password: scrypt, standard library.

Only the store-review sign-in uses it (``modules/account/review_login.py``): the server
keeps no other password. The hash is one line, ``scrypt$<n>$<r>$<p>$<salt>$<key>``, its
salt and key URL-safe base64 without padding, so it can be a Fly secret as it is.
``modules/account/review_password.py`` prints one for a password typed at the prompt.

Both functions are CPU work of about 50 ms (16 MiB of memory): callers run them off the
event loop (``core/blocking.py``).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
from dataclasses import dataclass

SCHEME = "scrypt"
# scrypt's cost: 128 * r * n bytes of memory (16 MiB) per check.
_N = 2**14
_R = 8
_P = 1
_SALT_BYTES = 16
_KEY_BYTES = 32
_MAX_KEY_BYTES = 64
# A hash read from the environment is held to these, so a mistyped cost cannot make each
# sign-in take seconds or a gigabyte, nor almost nothing.
_MIN_N = _N
_MAX_N = 2**16
_MAX_R = 16
_MAX_P = 4


@dataclass(frozen=True)
class _Hash:
    n: int
    r: int
    p: int
    salt: bytes
    key: bytes


def _encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(text: str) -> bytes:
    # validate: the lenient decoder skips characters outside the alphabet.
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


def _derive(password: str, *, n: int, r: int, p: int, salt: bytes, length: int) -> bytes:
    return hashlib.scrypt(
        # surrogatepass: JSON may carry a lone surrogate; it is still just a wrong password.
        password.encode("utf-8", "surrogatepass"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        maxmem=128 * r * n + 1024 * 1024,
        dklen=length,
    )


def _parsed(encoded: str) -> _Hash | None:
    """The hash's parts, or None for a line that is not one this module writes."""
    parts = encoded.strip().split("$")
    if len(parts) != 6 or parts[0] != SCHEME:
        return None
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt, key = _decode(parts[4]), _decode(parts[5])
    except (ValueError, binascii.Error):
        return None
    power_of_two = n > 1 and n & (n - 1) == 0
    if not (power_of_two and _MIN_N <= n <= _MAX_N and 0 < r <= _MAX_R and 0 < p <= _MAX_P):
        return None
    if n >= 2 ** (16 * r):
        return None  # OpenSSL refuses it: every check would fail with an error
    if len(salt) < _SALT_BYTES or not _KEY_BYTES <= len(key) <= _MAX_KEY_BYTES:
        return None
    return _Hash(n=n, r=r, p=p, salt=salt, key=key)


def is_password_hash(encoded: str) -> bool:
    """True for a line ``verify_password`` can check."""
    return _parsed(encoded) is not None


def hash_password(password: str) -> str:
    """A new hash of ``password`` with a fresh salt."""
    salt = secrets.token_bytes(_SALT_BYTES)
    key = _derive(password, n=_N, r=_R, p=_P, salt=salt, length=_KEY_BYTES)
    return f"{SCHEME}${_N}${_R}${_P}${_encode(salt)}${_encode(key)}"


def verify_password(password: str, encoded: str) -> bool:
    """Whether ``password`` is the one ``encoded`` was made from, compared in constant time.

    A malformed hash matches nothing.
    """
    parsed = _parsed(encoded)
    if parsed is None:
        return False
    key = _derive(
        password, n=parsed.n, r=parsed.r, p=parsed.p, salt=parsed.salt, length=len(parsed.key)
    )
    return hmac.compare_digest(key, parsed.key)
