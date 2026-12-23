"""The store-review sign-in: one email and password, for App Review and Play review.

A store reviewer needs an account of their own to try the app with (owner, 2026-12-06),
and can receive neither our sign-in codes (``email_code.py``) nor a Google or Apple sign-in
of ours. ``POST /auth/email`` accepts exactly one
account, set by ``REVIEW_LOGIN_EMAIL`` and ``REVIEW_LOGIN_PASSWORD_HASH``
(``core/settings/auth.py``); with either unset the route answers 404, as if it were not
there. The account is an ordinary Free one, so a reviewer tries the purchase in the
store's sandbox (docs/PRODUCTION.md, "Test purchases and App Review").

* **One answer for every miss.** A wrong email and a wrong password are both 401
  ``email_sign_in_failed`` and take the same time: the password is checked against the
  hash whatever email was typed, and the email is compared as a digest in constant time.
* **Limited before the check**, per IP and per email typed (``signin_limit.py``).
* **The password is never kept or logged.** It arrives as a ``SecretStr`` and is read
  only here.
* **Its own thread.** scrypt is ~50 ms of CPU and runs on the one-thread ``password`` pool
  (``core/blocking.py``), never the ``sign_in`` pool Google's verify uses; a try that finds
  it busy answers 503 ``sign_in_unavailable`` rather than queue.
"""

from __future__ import annotations

import hashlib
import hmac

from app.core.blocking import has_room, run_blocking
from app.core.config import Settings
from app.core.password_hash import verify_password
from app.exceptions import AuthenticationError

# The review account's identity: ``users.google_sub`` holds it as dev login's ``dev:``
# does, so no Google or Apple sign-in ever finds it.
SUBJECT_PREFIX = "review:"


def enabled(settings: Settings) -> bool:
    """On only when both the email and the hash are set."""
    return bool(settings.review_login_email.strip() and settings.review_login_password_hash.strip())


def normal_email(email: str) -> str:
    return email.strip().lower()


def subject(email: str) -> str:
    """The account's ``google_sub``: the configured email, normalized."""
    return f"{SUBJECT_PREFIX}{normal_email(email)}"


def _digest(email: str) -> bytes:
    # Equal-length digests: compare_digest on the raw text would leak its length.
    return hashlib.sha256(normal_email(email).encode()).digest()


def is_review_address(settings: Settings, email: str) -> bool:
    """``email`` is the review account's, while the review sign-in is on: email-code sign-in
    sends it no code, and the phone asks its password (``email_code.start``)."""
    return enabled(settings) and hmac.compare_digest(
        _digest(email), _digest(settings.review_login_email)
    )


class PasswordCheckBusyError(Exception):
    """The password thread is checking another try: answered 503 ``sign_in_unavailable``."""


def refused() -> AuthenticationError:
    return AuthenticationError("Wrong email or password", code="email_sign_in_failed")


async def check_credentials(settings: Settings, email: str, password: str) -> None:
    """Raises ``refused()`` unless ``email`` and ``password`` are the review account's.

    The hash is checked whether or not the email matches, so a wrong email costs what a
    wrong password does.
    """
    if not has_room("password"):
        raise PasswordCheckBusyError()
    email_matches = hmac.compare_digest(_digest(email), _digest(settings.review_login_email))
    password_matches = await run_blocking(
        "password", verify_password, password, settings.review_login_password_hash
    )
    if not (email_matches and password_matches):
        raise refused()
