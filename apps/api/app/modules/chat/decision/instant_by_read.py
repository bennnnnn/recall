"""An instant reply, or a solve, the turn's read says the message did not ask for gives way to
the model.

Two instant replies are decided by word rules before the read is in:

- "I don't have your location yet…", for a message the location rules call nearby. In 100
  everyday chats (QA, 2026-11-22) it answered "you think it means I am sad?" after a dream,
  "where do i find the table of contents" and "can i just check bestbuy.com", word for word.
  It stays only when the read says the answer needs facts that change (a place near them,
  today's weather): the read's ``live``.
- A subject's verified reply for a message the read says asks the last answer explained or
  carried on ("explain it simpler pls", "go on"): the same working again is no explanation.

And a subject's solve of such a line's own words goes whole: its card, its pictures and its
prompt block. The line talks about the last reply, so the numbers in it are that reply's, or
the user's doubt about it, never a new problem: "where did 3.33 A come from?? … your quiz says
the answer is 3 ohm" was solved as V = IR, 3.33 A through 3 Ω, and a checked 9.99 V card and a
circuit of it stood over the reply's right working (7.2 V, 2.4 Ω); "wouldnt V_th just be 10 V?"
got "The verified answer is 3.33 A"; "compute it step by step? x = 1..5, y = 62 71 68 80 85"
got a checked "x = 0.5, y = 2.04e9" under a right trend line (500-turn chat test,
2026-12-03). A follow-up the subjects rewrote into the problem it points back to ("why?" after
a projectile) keeps its solve: that answers the problem the reply explains.

The read is waited for at most ``live_read_wait_seconds``; with no read both stand, as before.
"""

from __future__ import annotations

import asyncio

from app.core.aio import settled_result
from app.core.config import Settings
from app.modules.chat.message_notes import lays_out_its_own, with_reader_note
from app.modules.chat.prompt.prompt_repeats import without_part
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.web_search import LOCATION_ASK_OPENING

# The read's kinds that ask the last answer talked through, never worked again.
TALKED_THROUGH = frozenset({"explain", "more"})


def _solved_its_own_words(ctx: StreamContext) -> bool:
    """A subject solved the line itself, not a problem it points back to, after earlier turns:
    the solve the read may say the line never asked for."""
    return ctx.verified_subject is not None and ctx.followup_problem is None and ctx.prior_count > 0


def _without_the_solve(ctx: StreamContext) -> None:
    """The line's solve goes: no card, no picture, and no result told to the reply. The
    subject's reply policy the block carried stays (the rules message gave its copy up for
    it), the scan-layout note the solve took away comes back, and the tool loop is not offered
    SymPy to solve the line again (``solve_set_aside``)."""
    verified = ctx.verified_subject
    blocks = [
        block.text.strip()
        for block in (verified, *(verified.question_parts if verified else ()))
        if block is not None and block.text.strip()
    ]
    messages: list[dict[str, str]] = []
    for message in ctx.prompt_messages:
        content = message.get("content")
        if message.get("role") == "system" and isinstance(content, str):
            for block in blocks:
                content = without_part(content, block)
            if not content.strip():
                continue
            message = {**message, "content": content}
        messages.append(message)
    exchange = list(ctx.recent_messages or [])
    if exchange and getattr(exchange[-1], "role", None) == "user":
        exchange = exchange[:-1]  # the completed exchange, as the notes read it
    if not lays_out_its_own(ctx.user_message_content or "", exchange):
        messages = with_reader_note(messages)
    ctx.prompt_messages = messages
    ctx.verified_subject = None
    ctx.solve_set_aside = True
    note_prompt_rule("read.explain_not_solved")


async def instant_reply_by_read(ctx: StreamContext, settings: Settings) -> None:
    """Drop an instant reply or a solve the read says the message did not ask for (module
    docstring)."""
    reply = ctx.instant_reply
    task = ctx.live_read
    if task is None or task.cancelled():
        return
    location_ask = bool(reply) and str(reply).startswith(LOCATION_ASK_OPENING)
    own_solve = not location_ask and _solved_its_own_words(ctx)
    if not location_ask and not own_solve and not (reply and ctx.verified_subject is not None):
        return
    if not task.done():
        await asyncio.wait([task], timeout=settings.live_read_wait_seconds)
    read = settled_result(task)
    if read is None:
        return
    if location_ask:
        if not read.searches:
            ctx.instant_reply = None
            note_prompt_rule("read.no_location_needed")
        return
    if read.follow not in TALKED_THROUGH:
        return
    if reply:
        ctx.instant_reply = None
        note_prompt_rule("read.explain_not_instant")
    if own_solve:
        _without_the_solve(ctx)
