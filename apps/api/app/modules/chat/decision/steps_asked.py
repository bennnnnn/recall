"""Remember whether a pending turn includes the steps question for its lifetime."""

from __future__ import annotations

import asyncio
import weakref
from dataclasses import dataclass
from typing import Any


@dataclass
class StepsAsked:
    """Whether a turn's read asks the steps question (``layout_questions.STEPS_QUESTION``): not
    after a lesson's cards or a lesson step, nor for a picture check, nor with the
    Decider's breaker open. The reply waits for a steps answer only when one is
    coming (``decided_turn._steps_at_stake``)."""

    asked: bool


# Each started read's steps question, by its task: gone with the task.
_STEPS_ASKED: weakref.WeakKeyDictionary[asyncio.Future[Any], StepsAsked] = (
    weakref.WeakKeyDictionary()
)


def note_steps_asked(task: asyncio.Future[Any], asked: StepsAsked) -> None:
    _STEPS_ASKED[task] = asked


def asks_steps(task: asyncio.Future[Any] | None) -> bool:
    """Whether the read ``task`` asks the steps question; False for no read or one not
    started by ``start_turn_decision``."""
    found = _STEPS_ASKED.get(task) if task is not None else None
    return found is not None and found.asked
