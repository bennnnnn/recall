"""Finalize pass for a money reply: the market note and the calculator card under it.

The ``calculator`` fence is the server's: one the model wrote is dropped on every turn,
and a money turn gets the one ``modules/money`` builds, with today's average when the
lookup that started with the turn found one. A reply in English whose stated payment is
not the card's gets the card's figures in a line (``money/agreement``). A stopped reply
adds nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.modules import todos as todos_service
from app.modules.chat.finalize.finalize_subjects import fallback_text
from app.services.subjects.registry import MONEY
from app.services.text.md_fence_scan import strip_closed_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

CALCULATOR_FENCE = "calculator"


async def attach_money_card(state: FinalizeState) -> str:
    text = state.text
    if CALCULATOR_FENCE in text:
        text = strip_closed_fences(text, CALCULATOR_FENCE).rstrip()
    turn = state.ctx.money
    if not MONEY.owns(turn) or state.was_cancelled or state.user_stopped:
        return text
    english = todos_service.message_language(state.ctx.user_message_content) is None
    # The chat's earlier replies, never the one a regenerate replaces: its note goes with it.
    backup = state.ctx.regenerate_backup
    redone = backup.message_id if backup is not None else None
    earlier = [
        content
        for row in state.ctx.recent_messages or ()
        if getattr(row, "role", None) == "assistant"
        and getattr(row, "id", None) != redone
        and isinstance(content := getattr(row, "content", None), str)
    ]
    text = await MONEY.finish(turn, text, state.settings, english=english, earlier=earlier)
    state.committed = fallback_text(text, server_text=state.server_text)
    return text
