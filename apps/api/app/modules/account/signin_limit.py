"""How often sign-in may run: Google and Apple per identity, with a looser per-IP backstop.

It was 30 a minute per IP for each provider, and the global REST limit (240 a minute per
unsigned IP) came first: behind one carrier NAT address the 31st person to sign in with
Google in a minute was refused. The budget that matters is the person's, read from the
verified token; the address keeps a limit only against floods. Token refresh does the
same (``refresh_limit.py``).

* **Per identity, 10 a minute.** Counted for the verified provider identity (provider +
  subject), after the token verifies and before an account is read or a session made.
  A person signs in by hand, once per device: five devices that each retry once stay
  under it. A client stuck in a loop, or a Google ID token replayed from many addresses
  (it lives an hour), mints at most 10 sessions a minute. Only a valid token for that
  identity spends it, so no one can lock another person out.
* **Per IP, ``signin_per_ip_per_minute`` (500) a minute, before the token is verified**,
  as refresh's. Ten times the old limit and above the global REST one: a lecture hall on
  one campus address, or a crowded carrier address at a launch peak, signs in within the
  minute. It was 600; a verify is cheap (provider keys are kept per process,
  ``gateways/signing_keys.py``: about 0.08 ms of CPU on sign-in's two threads per
  machine, ``core/blocking.py``), but people sign in once per device, so 500 a minute
  (30,000 an hour) from one address is still far past any real NAT peak while a single
  host gets about eight tries a second. A body that fails validation never gets that far. The
  global REST limit skips these two routes. The number is a setting (``core/settings/edge.py``).
* **Dev login, 30 a minute per IP**, unchanged and still under the global limit: it
  verifies no token, so there is no identity to key on (the email is the caller's
  choice), and it answers loopback callers only, where no carrier NAT sits.
* **Store-review login, 10 a minute per IP and 10 a minute per email typed**, both before
  the password is checked (``review_login.py``): it takes a password, so every try
  counts, right or wrong, and a wrong address spends its own budget and the IP's, never
  the review account's. Unlike Google's and Apple's, this budget is spent before anything
  is proven: whoever knows the review address can keep the reviewer out with 10 wrong
  tries a minute. The trade is deliberate: the address is only in the stores' review
  notes, a reviewer signs in a few times, and the limit is what keeps a guessed password
  from being tried faster.

* **Email codes** (``email_code.py``): ``CODE_SENDS_PER_IP_PER_HOUR`` starts from one IP
  (an IPv6 /64 is one IP: one host holds the whole block), then one code sent to an address
  a minute and ``CODE_SENDS_PER_HOUR`` an hour, all counted before the address is read: each
  send is an email, to an address anyone may type. Every code goes to the address's own
  inbox, so a start past the address's minute or hour sends nothing and points at the code
  already there (``code_send_allowed`` answers ``recent`` or ``busy``; the route asks
  whether a code is still live). Within the minute with none live (just used, or ended by
  wrong tries), the start waits out the minute. Past the hour with no live code, a code is
  sent: whoever starts for an address cannot keep its owner from one, and the hour still
  bounds the mail to one live code at a time. Each refusal says when its window ends
  (``Retry-After``). A refusal or uncertain delivery gives back the minute. A failure
  before delivery gives back both the minute and hour; the IP's count stays spent, so one IP cannot
  keep asking a failing provider. ``NO_ACCOUNT_EMAILS_PER_HOUR`` caps the "no account uses
  this address" emails over all addresses (``email_code.py`` makes a start past it look like
  a send). Guessing
  is bounded by the wrong tries, not the sends: past ``CODE_WRONG_TRIES_PER_DAY`` wrong
  codes for one address in a day it is sent no new code (a code already sent still signs
  in). The trade is deliberate: whoever spends those tries keeps the address's owner from
  a new code for the day, but must guess to do it; sending alone locks no one out.
  A code is checked under a budget of its own for the address (``require_identity``,
  "email_code": password tries never hold up a reset) and the per-IP backstop, and burns
  after its own wrong tries (``email_code.MAX_TRIES``).

* **Email and password** (``email_password.py``): ``SIGN_UPS_PER_IP_PER_HOUR`` new accounts
  from one IP (a /64 for IPv6): nobody proves an address at sign-up, so this bounds the
  accounts one host can make, and a class on one school address still signs up. Sign-in is
  counted per IP (``PASSWORD_PER_IP_LIMIT``) and per address (``require_identity``, "email")
  a minute, right or wrong, and past ``WRONG_PASSWORDS_PER_DAY`` for one address in a day no
  password is checked for it. As with codes, whoever spends those tries keeps the owner from
  signing in with the password that day; a new password by code clears them.

An identity is counted under an HMAC of it (the JWT secret, as quota carry-over does):
the raw subject never becomes a Redis key or a log line.

Each limit fails closed: while Redis is down no sign-in goes through. It raises
``RedisUnavailableError``, answered 503 ``sign_in_unavailable`` (``signin_refusals.py``):
the 429 it answered told people who had tried once that they had tried too often.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
from functools import partial
from typing import Literal, NamedTuple

from fastapi import Request
from redis.asyncio import Redis
from redis.asyncio.client import Pipeline

from app.core.client_ip import client_ip
from app.core.config import Settings
from app.core.rate_limit import allow_request_unless_down
from app.core.redis_counters import incr_with_ttl
from app.core.redis_watch import watched
from app.exceptions import RedisUnavailableError
from app.modules.account.email_authority import SignInProvider

logger = logging.getLogger(__name__)

PER_IDENTITY_LIMIT = 10
DEV_PER_IP_LIMIT = 30
REVIEW_PER_IP_LIMIT = 10
PASSWORD_PER_IP_LIMIT = 60
SIGN_UPS_PER_IP_PER_HOUR = 50
WRONG_PASSWORDS_PER_DAY = 100
WINDOW_SECONDS = 60
CODE_SENDS_PER_HOUR = 5
# One address's wrong codes a day: one in 20,000 of guessing a code in a day.
CODE_WRONG_TRIES_PER_DAY = 50
NO_ACCOUNT_EMAILS_PER_HOUR = 200
CODE_SENDS_PER_IP_PER_HOUR = 30
_HOUR_SECONDS = 60 * 60
_DAY_SECONDS = 24 * _HOUR_SECONDS


class SignInLimitedError(Exception):
    """This identity signed in ``PER_IDENTITY_LIMIT`` times this minute: the API answers 429."""


class SignInHeldError(Exception):
    """A limit of an hour or a day is spent: 429 ``sign_in_try_later``, in ``wait`` seconds."""

    def __init__(self, wait: int) -> None:
        super().__init__()
        self.wait = wait


async def address_allowed(redis: Redis, request: Request, settings: Settings) -> bool:
    """Counts a Google or Apple sign-in from this address: False past
    ``settings.signin_per_ip_per_minute``."""
    return await allow_request_unless_down(
        redis,
        f"rate:auth:signin:ip:{client_ip(request, settings)}",
        limit=settings.signin_per_ip_per_minute,
        window_seconds=WINDOW_SECONDS,
    )


async def dev_address_allowed(redis: Redis, request: Request, settings: Settings) -> bool:
    """Counts a dev login from this address: False past ``DEV_PER_IP_LIMIT``."""
    return await allow_request_unless_down(
        redis,
        f"rate:auth:dev:{client_ip(request, settings)}",
        limit=DEV_PER_IP_LIMIT,
        window_seconds=WINDOW_SECONDS,
    )


async def review_address_allowed(redis: Redis, request: Request, settings: Settings) -> bool:
    """Counts a store-review login from this address: False past ``REVIEW_PER_IP_LIMIT``."""
    return await allow_request_unless_down(
        redis,
        f"rate:auth:review:ip:{client_ip(request, settings)}",
        limit=REVIEW_PER_IP_LIMIT,
        window_seconds=WINDOW_SECONDS,
    )


async def password_address_allowed(redis: Redis, request: Request, settings: Settings) -> bool:
    """Counts a password sign-in from this address: False past ``PASSWORD_PER_IP_LIMIT``."""
    return await allow_request_unless_down(
        redis,
        f"rate:auth:password:ip:{_ip_bucket(client_ip(request, settings))}",
        limit=PASSWORD_PER_IP_LIMIT,
        window_seconds=WINDOW_SECONDS,
    )


async def require_sign_up(redis: Redis, request: Request, settings: Settings) -> None:
    """Counts a sign-up from this address; ``SignInHeldError`` past the hour's."""
    key = f"rate:auth:signup:ip:{_ip_bucket(client_ip(request, settings))}"
    if not await allow_request_unless_down(
        redis, key, limit=SIGN_UPS_PER_IP_PER_HOUR, window_seconds=_HOUR_SECONDS
    ):
        raise SignInHeldError(await _window_left(redis, key, _HOUR_SECONDS))


# "review": the store-review login, keyed by the email typed (``review_login.py``); "email":
# email-code sign-in, by the address in lower case (``email_code.py``).
LimitedIdentity = SignInProvider | Literal["review", "email", "email_code"]


def identity_key(settings: Settings, provider: LimitedIdentity, subject: str) -> str:
    """The identity's counter: an HMAC of provider and subject, never the subject itself."""
    digest = hmac.new(
        settings.jwt_secret.encode(),
        f"sign-in-limit:{provider}:{subject}".encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"rate:auth:signin:{provider}:{digest[:32]}"


async def require_identity(
    redis: Redis, settings: Settings, provider: LimitedIdentity, subject: str
) -> None:
    """Counts a sign-in for a verified identity; raises ``SignInLimitedError`` past the limit."""
    allowed = await allow_request_unless_down(
        redis,
        identity_key(settings, provider, subject),
        limit=PER_IDENTITY_LIMIT,
        window_seconds=WINDOW_SECONDS,
    )
    if not allowed:
        raise SignInLimitedError()


CodeSend = Literal["send", "recent", "busy", "refused"]


class CodeSendAnswer(NamedTuple):
    """``code_send_allowed``'s verdict, and for ``refused`` or ``recent`` the seconds until
    the window that stopped the start ends: the ``Retry-After`` the start answers with."""

    verdict: CodeSend
    wait: int = 0


async def code_send_allowed(
    redis: Redis, request: Request, settings: Settings, address: str
) -> CodeSendAnswer:
    """Counts an email-code start for ``address`` (lower case) from this IP: ``refused`` past
    ``CODE_SENDS_PER_IP_PER_HOUR`` an hour for the IP or the address's
    ``CODE_WRONG_TRIES_PER_DAY``; ``recent`` for a second start within the address's minute
    (a live code stands, else the start waits out the minute); ``busy`` past its
    ``CODE_SENDS_PER_HOUR`` (a live code stands, else one is sent); else ``send``. The IP is
    counted first, so an IP past its own budget spends no address's, and a refused start
    gives its minute back, so a retry is refused again rather than told a code was sent."""
    ip_key = f"rate:auth:email_code:ip:{_ip_bucket(client_ip(request, settings))}"
    if not await allow_request_unless_down(
        redis, ip_key, limit=CODE_SENDS_PER_IP_PER_HOUR, window_seconds=_HOUR_SECONDS
    ):
        return CodeSendAnswer("refused", await _window_left(redis, ip_key, _HOUR_SECONDS))
    minute, hour = _address_budgets(settings, address)
    # One reservation. A second start must not increment a failed send's debt.
    try:
        reserved = await redis.set(minute[0], 1, nx=True, ex=minute[2])
    except Exception as exc:
        raise RedisUnavailableError() from exc
    if not reserved:
        return CodeSendAnswer("recent", await _window_left(redis, minute[0], minute[2]))
    wrong_key = _wrong_key(settings, address)
    try:
        wrong = int(await redis.get(wrong_key) or 0)
    except Exception as exc:
        raise RedisUnavailableError() from exc
    if wrong >= CODE_WRONG_TRIES_PER_DAY:
        await code_send_refund(redis, settings, address, minute_only=True)
        return CodeSendAnswer("refused", await _window_left(redis, wrong_key, _DAY_SECONDS))
    if not await allow_request_unless_down(redis, hour[0], limit=hour[1], window_seconds=hour[2]):
        return CodeSendAnswer("busy")
    return CodeSendAnswer("send")


async def _give_back(counter: str, pipe: Pipeline) -> None:
    """One count back to ``counter`` while it holds any: a refund landing after its window
    ended must never make it -1 in a new one (review of #3199)."""
    await pipe.watch(counter)
    if int(await pipe.get(counter) or 0) > 0:
        pipe.multi()
        if counter.endswith(":send:minute"):
            pipe.delete(counter)
        else:
            pipe.decr(counter)
        await pipe.execute()


async def _window_left(redis: Redis, key: str, window: int) -> int:
    """Seconds until ``key``'s window ends; the whole window when its TTL cannot be read
    (a refusal must still say when to come back, and a wait too long is only cautious)."""
    try:
        left = int(await redis.ttl(key))
    except Exception:
        logger.warning("Sign-in limit window not read", exc_info=True)
        return window
    return left if 0 < left <= window else window


async def note_wrong_code(redis: Redis, settings: Settings, address: str) -> None:
    """Counts one wrong code for ``address`` toward its ``CODE_WRONG_TRIES_PER_DAY``."""
    try:
        await incr_with_ttl(redis, _wrong_key(settings, address), 1, _DAY_SECONDS)
    except Exception as exc:
        raise RedisUnavailableError() from exc


def _wrong_password_key(settings: Settings, address: str) -> str:
    return f"{identity_key(settings, 'email', address)}:wrong_password:day"


async def require_password_tries(redis: Redis, settings: Settings, address: str) -> None:
    """``SignInHeldError`` once ``address`` had its ``WRONG_PASSWORDS_PER_DAY``."""
    key = _wrong_password_key(settings, address)
    try:
        wrong = int(await redis.get(key) or 0)
    except Exception as exc:
        raise RedisUnavailableError() from exc
    if wrong >= WRONG_PASSWORDS_PER_DAY:
        raise SignInHeldError(await _window_left(redis, key, _DAY_SECONDS))


async def note_wrong_password(redis: Redis, settings: Settings, address: str) -> None:
    """Counts one wrong password for ``address`` toward its ``WRONG_PASSWORDS_PER_DAY``."""
    try:
        await incr_with_ttl(redis, _wrong_password_key(settings, address), 1, _DAY_SECONDS)
    except Exception as exc:
        raise RedisUnavailableError() from exc


async def clear_wrong_passwords(redis: Redis, settings: Settings, address: str) -> None:
    """A new password starts with no wrong tries. Best effort: the count ends in a day."""
    try:
        await redis.delete(_wrong_password_key(settings, address))
    except Exception:
        logger.warning("Wrong-password count not cleared", exc_info=True)


def _mailbox(address: str) -> str:
    """Recipient for delivery limits only. Account identity and code lookup stay exact."""
    local, _, domain = address.rpartition("@")
    if domain in {"gmail.com", "googlemail.com"}:
        return local.partition("+")[0].replace(".", "") + "@gmail.com"
    return address


async def no_account_email_allowed(redis: Redis, settings: Settings, address: str) -> bool:
    """Counts one "no account uses this address" email: False past
    ``NO_ACCOUNT_EMAILS_PER_HOUR`` over every address."""
    recipient = identity_key(settings, "email", _mailbox(address))
    if not await allow_request_unless_down(
        redis, f"{recipient}:no_account", limit=CODE_SENDS_PER_HOUR, window_seconds=_HOUR_SECONDS
    ):
        return False
    return await allow_request_unless_down(
        redis,
        "rate:auth:email_code:no_account",
        limit=NO_ACCOUNT_EMAILS_PER_HOUR,
        window_seconds=_HOUR_SECONDS,
    )


async def code_send_refund(
    redis: Redis, settings: Settings, address: str, *, minute_only: bool = False
) -> None:
    """Gives back the address's count for a start that sent nothing (the provider did not
    take it, or the start failed before), so the next start can send at once; with
    ``minute_only``, only its minute (a refused start, whose hour stays spent). Best effort:
    a counter left counted expires with its window."""
    budgets = _address_budgets(settings, address)
    try:
        for counter, _, _ in budgets[:1] if minute_only else budgets:
            await watched(redis, partial(_give_back, counter))
    except Exception:
        logger.warning("Email-code send count not given back", exc_info=True)


def _ip_bucket(ip: str) -> str:
    """An IPv6 address's /64: one host or home router holds the whole block."""
    try:
        parsed = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if parsed.version == 6:
        return str(ipaddress.ip_network(f"{parsed}/64", strict=False).network_address) + "/64"
    return ip


def _wrong_key(settings: Settings, address: str) -> str:
    return f"{identity_key(settings, 'email', address)}:wrong:day"


def _address_budgets(settings: Settings, address: str) -> tuple[tuple[str, int, int], ...]:
    key = identity_key(settings, "email", _mailbox(address))
    return (
        (f"{key}:send:minute", 1, WINDOW_SECONDS),
        (f"{key}:send:hour", CODE_SENDS_PER_HOUR, _HOUR_SECONDS),
    )
