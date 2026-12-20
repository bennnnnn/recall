"""What one chat turn has spent so far, and the nano-dollar unit costs are kept in
(``gateways/stream_usage`` counts a call's cost in it too).

``gateways/llm_spend`` adds every model call and reported cost it meters while a turn runs
(a scan's Mathpix OCR included), and ``core/spend_counter.record_global_spend`` every other
paid call it waits for (a search, a photo lookup, a picture); the turn trace opens the turn's spend, binds it to each step of the turn's stream
(``spending``), and finalize reads it. Calls the turn does not wait for run
``outside_turn``, and voice is never a turn's. Kept
apart from the gateway so the turn trace, which the SymPy worker imports, pulls in no model
client.
"""

from collections.abc import Awaitable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

# Dollars are counted in billionths: a call's cost to the nano-dollar, summed exactly.
_NANO = 1_000_000_000


def nano_usd(usd: float) -> int:
    return round(usd * _NANO)


def usd(nano: int) -> float:
    return nano / _NANO


@dataclass
class TurnSpend:
    """A turn's spend so far, in billionths of a dollar."""

    nano: int = 0


_TURN_SPEND: ContextVar[TurnSpend | None] = ContextVar("turn_spend", default=None)


def begin_turn_spend() -> TurnSpend:
    """Open a turn's spend: every call metered from here in this task, and in the tasks it
    starts, adds to it. A call still running when the turn settles (a reader the reply
    stopped waiting for) is counted globally only."""
    spend = TurnSpend()
    _TURN_SPEND.set(spend)
    return spend


@contextmanager
def spending(spend: TurnSpend) -> Iterator[None]:
    """``spend`` is the current turn's for one step of its stream. A turn's generator runs
    in whichever task resumes it: after a Stop, ``finish_open_stream`` resumes it in the
    socket's task, where no turn's spend is set, and the finalize task it starts would read
    none. Unset again after the step, so the resuming task keeps no turn's spend."""
    token = _TURN_SPEND.set(spend)
    try:
        yield
    finally:
        _TURN_SPEND.reset(token)


async def outside_turn[T](work: Awaitable[T]) -> T:
    """Run ``work`` in its own task (``asyncio.create_task(outside_turn(...))``) with no
    turn's spend: a call the turn does not wait for to settle (its follow-up questions, an
    answer photo, a picture beside the reply) would otherwise count or not by when it ended.
    Such calls count on the Redis spend counter only."""
    _TURN_SPEND.set(None)
    return await work


def add_to_turn_spend(nano: int) -> None:
    """Add a paid call's cost to the current turn's spend; nothing outside a turn."""
    spend = _TURN_SPEND.get()
    if spend is not None:
        spend.nano += nano


def turn_spend_usd() -> float | None:
    """What the current turn has spent so far; None outside a turn."""
    spend = _TURN_SPEND.get()
    return usd(spend.nano) if spend is not None else None
