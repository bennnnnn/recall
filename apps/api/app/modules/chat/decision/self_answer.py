"""A line the self read says asks what Recall knows about the user, on a prompt built without
the self answer's rules: those rules, and which facts are saved, beside the line.

A store small enough to read whole is never read again for the self read
(``prompt.prompt_context``), so nothing waits for it there, and the prompt keeps the note
(``prompt.prompt_memory.late_self_note``) for the turn's read to add. Play keeps its own
prompt.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.config import Settings
from app.modules.chat.prompt.prompt_memory import with_self_answer
from app.modules.chat.turn_trace import note_prompt_rule

if TYPE_CHECKING:
    from app.modules.chat.turn_prep.context import StreamContext


async def answer_a_self_question(ctx: StreamContext, settings: Settings) -> None:
    """The self answer's note beside the line when the self read says yes, taken only if it is
    in: begun with the turn's read, it is never waited for. Waited for until the read's
    deadline, it gave a turn whose read was not waited for (Auto off, a lesson step) up to
    1.2 s that main never had (review 2 of #3062)."""
    if ctx.play:
        return
    messages = await with_self_answer(settings, ctx.prompt_messages, ctx.self_note, wait=0.0)
    if messages is None:
        return
    note_prompt_rule("read.self_answer")
    ctx.prompt_messages = messages
