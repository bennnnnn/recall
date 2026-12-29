"""What a refused sign-in answers: its status, and a code the login screen words.

The login screen showed the server's English as it came ("Invalid Google ID token",
"Google sign-in is unavailable right now", "Apple email address is not verified") in
every language. Each refusal of ``/auth/google``, ``/auth/apple``, ``/auth/dev``,
``/auth/email`` and its routes (``/signup``, ``/start``, ``/code``) now
names a code (``docs/fixtures/error_codes.json``), and the phone shows
its own line for it:

* **401** ``google_token_invalid``, ``apple_token_invalid``, ``apple_key_unknown``: the
  token does not verify. ``google_email_unverified``, ``apple_email_unverified``: the
  provider has not verified the address. ``google_email_missing``,
  ``apple_email_missing``: a new account, and the provider shared no address.
  ``apple_not_configured``: this server has no Apple client id. ``email_sign_in_failed``:
  the email or password is wrong, one answer for both (``email_password.py``).
  ``email_code_wrong``, ``email_code_expired``: an emailed code that is not
  the one sent, or none to check (``email_code.py``).
* **403** ``dev_auth_disabled``: dev login is off.
* **409** ``account_exists`` (``email_authority.py``).
* **429** ``sign_in_rate_limited``: this identity or address signed in too often
  (``signin_limit.py``), or an email-code start came within the address's minute with no
  code live. ``email_code_limited``: an email-code start past its IP's hour or its
  address's wrong codes for the day, a wait of up to a day the phone words as "later".
  ``sign_in_try_later``: an address's wrong passwords for the day, or an IP's sign-ups for
  the hour. Each sends the window's own ``Retry-After``.
* **422** ``email_code_undeliverable``: the email provider refused the address for good.
* **503** ``email_code_unsent``: the code's email could not be sent.
  ``google_unavailable``, ``apple_unavailable``: the provider's keys could not be
  fetched, so the token was not judged: retry, never a 401 the app reads as signed out.
  ``sign_in_unavailable``: Redis (the limits, the sessions) or Postgres (the account) is
  down, or the store-review login's password thread is busy with another try. The limits
  still fail closed, so nothing signs in unlimited; it was answered as a 429 "too many
  attempts", or with an uncoded English 503.

A body that fails validation keeps FastAPI's 422, and a dev login from another host its
bare 404: the phone words each as a failed sign-in.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from app.core.unavailable import UNAVAILABLE_EXCEPTIONS
from app.exceptions import AuthenticationError, DomainError, RedisUnavailableError
from app.modules.account import review_login, signin_limit
from app.modules.account import service as auth_service

logger = logging.getLogger(__name__)

_RETRY_AFTER_SECONDS = 5
# Redis (a limit, the session store) or Postgres (the account) did not answer.
_OUTAGES: tuple[type[Exception], ...] = (RedisUnavailableError, *UNAVAILABLE_EXCEPTIONS)


class SignInRefusedError(DomainError):
    """A sign-in the API turns away: 401 unless it says otherwise."""

    status_code = 401
    default_code = "sign_in_failed"


def rate_limited(wait: int = signin_limit.WINDOW_SECONDS) -> SignInRefusedError:
    return SignInRefusedError(
        "Too many login attempts. Try again shortly.",
        status_code=429,
        code="sign_in_rate_limited",
        headers={"Retry-After": str(wait)},
    )


def code_limited(wait: int) -> SignInRefusedError:
    """An email-code start past a window of an hour or a day (``signin_limit``): "a minute"
    would send its user back every minute to be refused again (review of #3199)."""
    return SignInRefusedError(
        "Too many sign-in codes asked for. Try again later.",
        status_code=429,
        code="email_code_limited",
        headers={"Retry-After": str(wait)},
    )


def try_later(wait: int) -> SignInRefusedError:
    """A password sign-in or a sign-up past a window of an hour or a day."""
    return SignInRefusedError(
        "Too many tries. Try again later.",
        status_code=429,
        code="sign_in_try_later",
        headers={"Retry-After": str(wait)},
    )


def unavailable() -> SignInRefusedError:
    return SignInRefusedError(
        "Sign-in is unavailable right now. Try again in a moment.",
        status_code=503,
        code="sign_in_unavailable",
        headers={"Retry-After": str(_RETRY_AFTER_SECONDS)},
    )


def dev_disabled() -> SignInRefusedError:
    return SignInRefusedError("Dev auth disabled", status_code=403, code="dev_auth_disabled")


@contextmanager
def refusals() -> Iterator[None]:
    """Answers each way a sign-in fails in its block with its status and code."""
    try:
        yield
    except signin_limit.SignInLimitedError as exc:
        raise rate_limited() from exc
    except signin_limit.SignInHeldError as exc:
        raise try_later(exc.wait) from exc
    except review_login.PasswordCheckBusyError as exc:
        raise unavailable() from exc
    except (auth_service.GoogleAuthUnavailableError, auth_service.AppleAuthUnavailableError) as exc:
        raise SignInRefusedError(
            str(exc),
            status_code=503,
            code=exc.code,
            headers={"Retry-After": str(_RETRY_AFTER_SECONDS)},
        ) from exc
    except AuthenticationError as exc:
        raise SignInRefusedError(str(exc), code=exc.code) from exc
    except _OUTAGES as exc:
        logger.warning("Sign-in unavailable: %s", type(exc).__name__, exc_info=exc)
        raise unavailable() from exc
