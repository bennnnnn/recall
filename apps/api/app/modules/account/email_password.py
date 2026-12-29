"""Accounts with an email and a password (owner, 2026-12-29).

Anyone can create one and sign in to it (``service.sign_up_with_email``,
``service.login_with_password``), beside Google and Apple. A code is emailed only to set a new
password (``email_code.py``), so sign-up shows nothing about who holds the address. What keeps
that safe:

* **The address's owner wins.** Google or Apple, when it owns the address
  (``email_authority.py``), and an emailed code each prove the address. The first drops a
  password typed at sign-up, the second replaces it, and both end every session the account
  had: whoever registered someone else's address loses it (``service``).
* **One answer for every miss** at sign-in: a wrong password, no account and an account with
  no password are all 401 ``email_sign_in_failed`` and take the same time, a hash being
  checked either way. Sign-up has to say that an address is taken.
* **Limits** (``signin_limit.py``): sign-ups per IP, tries per IP and per address a minute,
  and an address's wrong passwords a day, which a new password by code clears.
* **Only the hash is kept** (``core/password_hash.py``), in a table no other read touches,
  and the hashing runs on its own threads (``core/blocking.py``), a try that finds none free
  within a second being refused rather than queued.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.blocking import has_room, run_blocking
from app.core.password_hash import hash_password, verify_password
from app.models.orm import User
from app.modules.account import passwords_repository
from app.modules.account.email_authority import SignInWay
from app.modules.account.review_login import PasswordCheckBusyError

# Checked when the address has no password, so that miss takes as long as a wrong one: the
# hash of a random password nobody kept.
_NO_PASSWORD = "scrypt$16384$8$1$iXGcmam_zU6i2jKc1g1caA$SwVzRayB_zpGuVZQPgpU-i5bvYysDl9BI2lO-5CK-TU"  # noqa: S105


_THREAD_WAIT_SECONDS = 1.0
_THREAD_LOOK_SECONDS = 0.05


async def _on_password_thread[T](fn: Callable[..., T], *args: Any) -> T:
    """``fn(*args)`` on a password thread. The caller holds a database connection, so a flood
    of tries must not line up here."""
    waited = 0.0
    while not has_room("password"):
        if waited >= _THREAD_WAIT_SECONDS:
            raise PasswordCheckBusyError()
        await asyncio.sleep(_THREAD_LOOK_SECONDS)
        waited += _THREAD_LOOK_SECONDS
    return await run_blocking("password", fn, *args)


async def hashed(password: str) -> str:
    return await _on_password_thread(hash_password, password)


async def matches(session: AsyncSession, user: User | None, password: str) -> bool:
    """Whether ``password`` is ``user``'s; as slow with no user, or one without a password.

    Locked, so a new password set meanwhile waits for this sign-in and then ends its session.
    """
    stored = None if user is None else await passwords_repository.get_locked(session, user.id)
    encoded = _NO_PASSWORD if stored is None else stored.password_hash
    right = await _on_password_thread(verify_password, password, encoded)
    return right and stored is not None


async def sign_in_way(session: AsyncSession, user: User) -> SignInWay:
    """How the account at a taken address signs in, for the person trying to register it."""
    if await passwords_repository.get(session, user.id) is not None:
        return "email"
    if user.google_sub:
        return "google"
    return "apple" if user.apple_sub else "email"
