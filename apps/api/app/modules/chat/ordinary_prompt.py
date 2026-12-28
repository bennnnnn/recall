"""Ordinary chat's own prompt: the turn's read calls the message everyday chat, and the reply
gets one short text of rules in place of the packs that drafts, code, lessons and calculations
need.

"For ordinary chat, it must be fast" (the owner, 2026-11-22), and "make the prompt instructions
shorter and clear, and all cached" (2026-12-28). The full prompt says ~31,000 characters of rules
to a question about dinner; this one ~13,000, and its first message (``EVERYDAY_RULES``) is the
same text for every user, so a provider's cache serves it to the next one.

The prompt is built before the read is in (``prompt_builder``). A turn that may be ordinary chat
(no draft, code, lesson, chart, subject, reminder, setting or several requests, nothing about the
user: ``prompt_sections.may_be_ordinary``, ``everyday_shape``) also gets its three system messages
rendered for it, held beside the prompt: the rules, the user's own lines and what the message's
words ask for, and the context after the history. When the read says the message is everyday
chat, with no result to work out, no picture to draw and no hard reasoning (``is_ordinary``),
``decided_turn`` puts them in place before anything else changes the prompt. With no read in
time, or any other answer, the full prompt stands. The history keeps its place.

The same turn rendered as play is held beside them (``play_turn``): when the read says the
message is play to answer in kind, its rules message and its context after the history (no
scan layout, no clock) take the place of both.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision

# The effort of a question an ordinary reply answers: one the read calls hard keeps the full
# rules, as its thinking does.
_ORDINARY_EFFORTS = frozenset({"none", "low"})
# A photo above the answer is an everyday reply's; a graph, a diagram, a molecule or a
# painting is drawn under its own contract.
_ORDINARY_PICTURES = frozenset({"none", "photo"})


# The turn's stable, rules and context system messages, in that order.
Rendering = tuple[str, str, str]


@dataclass(frozen=True)
class OrdinaryPrompt:
    """The turn's three system messages as built, and what takes their place in ordinary chat
    and in play (``play_turn``); None where the turn has no such rendering."""

    built: Rendering
    everyday: Rendering | None = None
    play: Rendering | None = None

    def apply(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """``messages`` for ordinary chat; None when the turn has no such rendering, or any of
        the three changed since it was built (the caller keeps the full prompt then)."""
        return self._put(messages, self.everyday)

    def apply_play(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
        """``messages`` for play, as ``apply``."""
        return self._put(messages, self.play)

    def _put(
        self, messages: list[dict[str, Any]], instead: Rendering | None
    ) -> list[dict[str, Any]] | None:
        out: list[dict[str, Any]] | None = messages if instead else None
        for built, new in zip(self.built, instead or (), strict=False):
            if out is not None and built != new:
                out = _swapped(out, built, new)
        return out


def _swapped(
    messages: list[dict[str, Any]], built: str, instead: str
) -> list[dict[str, Any]] | None:
    """``messages`` with ``instead`` in the first system message that holds ``built``."""
    for index, message in enumerate(messages):
        if message.get("role") == "system" and message.get("content") == built:
            return [*messages[:index], {**message, "content": instead}, *messages[index + 1 :]]
    return None


def is_ordinary(read: TurnDecision) -> bool:
    """The read calls the message everyday chat: no subject, no result worked out, no picture
    drawn for it, and not a hard question."""
    return (
        read.subject == "everyday"
        and read.work is not True
        and read.effort in _ORDINARY_EFFORTS
        and (read.picture is None or read.picture in _ORDINARY_PICTURES)
    )
