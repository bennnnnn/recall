"""What one chat turn has spent so far, and the nano-dollar unit costs are kept in
(``gateways/stream_usage`` counts a call's cost in it too).

``gateways/llm_spend`` adds every model call it meters while a turn runs, and
``core/spend_counter.record_global_spend`` every other paid call (a search, a photo lookup,
a picture, OCR, voice); the turn trace opens the turn's spend and finalize reads it. Kept
apart from the gateway so the turn trace, which the SymPy worker imports, pulls in no model
client.
"""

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


def add_to_turn_spend(nano: int) -> None:
    """Add a paid call's cost to the current turn's spend; nothing outside a turn."""
    spend = _TURN_SPEND.get()
    if spend is not None:
        spend.nano += nano


def turn_spend_usd() -> float | None:
    """What the current turn has spent so far; None outside a turn."""
    spend = _TURN_SPEND.get()
    return usd(spend.nano) if spend is not None else None
