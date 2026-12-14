"""A line the self read says asks what Recall knows about the user, on a prompt built without
the self answer's rules: those rules, and which facts are saved, beside the line.

A store small enough to read whole is never read again for the self read
(``prompt.prompt_context``), so nothing waits for it there, and the prompt keeps the note
(``prompt.prompt_memory.late_self_note``) for the turn's read to add. Play keeps its own
prompt.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from app.core.config import Settings
from app.modules.chat.prompt.prompt_memory import with_self_answer
from app.modules.chat.turn_trace import note_prompt_rule

if TYPE_CHECKING:
    from app.modules.chat.turn_prep.context import StreamContext


async def answer_a_self_question(ctx: StreamContext, settings: Settings, deadline: float) -> None:
    """The self answer's note beside the line when the self read says yes, waited for only
    until ``deadline``, the end of the reply's wait for the turn's read (loop time): a turn
    whose read was not waited for, or was late, takes the self read only if it is in."""
    if ctx.play:
        return
    wait = deadline - asyncio.get_running_loop().time()
    messages = await with_self_answer(settings, ctx.prompt_messages, ctx.self_note, wait=wait)
    if messages is None:
        return
    note_prompt_rule("read.self_answer")
    ctx.prompt_messages = messages
