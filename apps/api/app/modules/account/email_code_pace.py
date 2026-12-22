"""How a real sign-in email send looks from outside, for a start that sends none.

Past ``signin_limit.NO_ACCOUNT_EMAILS_PER_HOUR`` a no-account start sends nothing, yet must
answer as a send would: a fast answer, or a 200 while the provider is down, would say the
address has no account (review of #3199). ``stand_in`` takes as long as this process's recent
sends took and fails as they did: email off or unconfigured answers as a skipped send, and a
provider that failed the last send within ``_FAILURE_HOLDS_SECONDS`` as a failed one, after as
long as that failed call took (a timeout's 15 s, not a good send's 0.4 s), and with its lost
answer when it had one: an account address's code is then kept, and so is this start's.
"""

from __future__ import annotations

import asyncio
import random
import statistics
import time
from collections import deque

from app.core.config import Settings
from app.gateways import email_gateway

# Recent sends: (finished at, seconds taken, result). Per process: an API machine paces its own.
_RECENT: deque[tuple[float, float, email_gateway.EmailResult]] = deque(maxlen=20)
# With no send seen yet, about what a Resend call takes.
_DEFAULT_SECONDS = 0.4
# A failed send stands for the provider's state this long.
_FAILURE_HOLDS_SECONDS = 120.0
# A stand-in never waits longer than a send could (``RESEND_TIMEOUT_SECONDS``).
_MAX_SECONDS = email_gateway.RESEND_TIMEOUT_SECONDS


def note(seconds: float, result: email_gateway.EmailResult) -> None:
    """Record one real send: how long the provider call took and what became of it."""
    _RECENT.append((time.monotonic(), seconds, result))


def forget() -> None:
    """Drop what was recorded (tests)."""
    _RECENT.clear()


async def stand_in(settings: Settings) -> email_gateway.EmailResult:
    """Wait as a send would, then answer as the last sends did; sends nothing."""
    if not email_gateway.can_send(settings):
        return email_gateway.EmailResult(email_gateway.EmailOutcome.SKIPPED)
    failing = _failing_now()
    if failing is not None:
        typical, result = failing
    else:
        durations = [seconds for _, seconds, done in _RECENT if done.sent]
        typical = statistics.median(durations) if durations else _DEFAULT_SECONDS
        result = email_gateway.EmailResult(email_gateway.EmailOutcome.SENT)
    # Spread like real calls: a constant wait would itself be a tell.
    await asyncio.sleep(min(_MAX_SECONDS, typical * random.uniform(0.8, 1.25)))  # noqa: S311
    return result


def _failing_now() -> tuple[float, email_gateway.EmailResult] | None:
    """How long the last send took and its failure, when it failed within
    ``_FAILURE_HOLDS_SECONDS``."""
    if not _RECENT:
        return None
    finished_at, seconds, result = _RECENT[-1]
    if result.sent or time.monotonic() - finished_at >= _FAILURE_HOLDS_SECONDS:
        return None
    return seconds, result
