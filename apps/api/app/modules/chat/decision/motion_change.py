"""Read the requested transformation, never a model-generated replacement problem."""

from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel

from app.core.config import Settings
from app.core.readings import read_off_loop
from app.modules.chat.decision.referent_read import ask_read, chat_before
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER
from app.services.subjects.registry import motion_change_options

_SYSTEM = (
    "Classify the latest message relative to the solved collision. Choose reverse only "
    "if the user wants the same final velocity question solved again with the sole "
    "initially moving body's initial velocity reversed. Everything else must stay "
    "unchanged. They may also want to see the new motion. Choose other for negation, "
    "a different body, reversing playback, a different quantity, any further changes, "
    "another task, a conceptual question, or ambiguity. Set animate true only if "
    "the user requests a visual. Return JSON with change and animate."
)


class MotionPick(BaseModel):
    change: Literal["reverse", "other"]
    animate: bool


async def changed_motion(settings: Settings, line: str, recent: Sequence[Any]) -> str | None:
    """Ask only when the adjacent verified exchange supports a unique transformation."""
    if (
        not settings.referent_read_enabled
        or not recent
        or not line
        or len(line) > 300
        or any(c.isdigit() for c in line)
    ):
        return None
    chat = chat_before(recent, line)
    if len(chat) < 2 or VERIFIED_ANSWER_MARKER not in chat[-1][1]:
        return None
    options = await read_off_loop(
        motion_change_options, chat, timeout=settings.subject_read_timeout_seconds
    )
    if not options:
        return None
    prior, reversed_problem = options
    read = await ask_read(settings, _SYSTEM, line, prior, MotionPick)
    if not read or read.change != "reverse":
        return None
    return reversed_problem + (" Animate the collision." if read.animate else "")
