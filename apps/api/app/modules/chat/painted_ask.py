"""A painting the turn's read asks for in words the intercept does not read.

The intercept paints a picture when the words find one to paint and the read says the
message asks for it (``turn_intercepts``, ``drawn_picture.read_asks``); the words are English
phrasings and a few shapes in the app's other languages. "hazme un dibujo de una enfermera
superheroína con capa" and "genera una imagen de una enfermera superheroína con capa" were
read as asking for a picture, the words found none, and the reply said "No puedo generar
imágenes" with ASCII art or a prompt for another app; the same ask in English was painted in
5 s (sofia#127-#129, 2026-12-06).

So the read decides in every language: when it says the message asks for an imagined
picture and nothing answered the turn with one, a fast model writes what to paint from the
message and the chat (one small call, only on these turns), the picture is painted beside
the reply and goes above it (``images.reply_picture``, as a multi-part message's does), and
a note beside the message tells the reply it is coming. No read, a read that asks for none,
a picture the app draws itself, a plan without pictures or painting switched off: as before.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from app.core.aio import settled_result
from app.core.config import Settings
from app.modules.billing.entitlements import can_use
from app.modules.chat.decision.referent_read import ask_read, chat_before
from app.modules.chat.drawn_picture import app_draws, read_asks
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt_constants.visuals import PAINTING_UNDER_WAY_NOTE
from app.modules.chat.reply_language import line_language
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.images.reply_picture import ReplyPicture
from app.services.text.text_normalize import collapse_ws

if TYPE_CHECKING:
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext

_SYSTEM = (
    "The user's latest message asks for a picture to be painted. Write the prompt an image "
    "model paints it from, in English, whatever language the message is in: what the "
    "picture shows (its subject, what they wear or do, the setting, the style), in one or "
    "two sentences, from the message and, for a word like it or that, the conversation. "
    "Leave out the request itself, who it is for and why. Reply with JSON only: "
    '{"prompt": "..."}.'
)
# The last exchanges, each line cut: enough to say what "it" is.
_MESSAGES = 4
_LINE_CHARS = 300
_PROMPT_CHARS = 600


class PaintingPrompt(BaseModel):
    prompt: str = Field(default="", max_length=_PROMPT_CHARS)


def asks_for_a_painting(ctx: StreamContext, settings: Settings, read: TurnDecision | None) -> bool:
    """The read says the message asks for an imagined picture, nothing has answered it with
    one yet, the app draws no picture in its place, and this user may have one painted."""
    if read is None or not read_asks(read, "image") or app_draws(read, ctx.verified_subject):
        return False
    if ctx.reply_picture is not None or ctx.picture_declined or ctx.instant_reply:
        return False
    user = ctx.user
    return (
        user is not None
        and settings.image_generation_enabled
        and can_use(user, "image_generation", settings)
    )


async def paint_what_the_read_asks(ctx: StreamContext, settings: Settings) -> None:
    """Paint the picture the read says the message asks for (the module docstring). Asks
    nothing of a read still out: the reply's own wait for it is over."""
    read = settled_result(ctx.live_read) if isinstance(ctx.live_read, asyncio.Future) else None
    if not asks_for_a_painting(ctx, settings, read) or ctx.user is None:
        return
    line = ctx.user_message_content or ""
    prompt = await _painting_prompt(settings, line, ctx.recent_messages or [])
    note_prompt_rule("read.paints")
    ctx.reply_picture = ReplyPicture.start(
        settings,
        user=ctx.user,
        chat_id=ctx.chat_id,
        prompt=prompt,
        language=line_language(line, ctx.user.locale),
    )
    # A painting above the reply, never a looked-up photo beside it.
    ctx.no_answer_photo = True
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, PAINTING_UNDER_WAY_NOTE)


async def _painting_prompt(settings: Settings, line: str, recent: list[object]) -> str:
    """What to paint, as a fast model writes it; the message itself when there is no
    answer (an image model reads every language)."""
    before = chat_before(recent, line)[-_MESSAGES:]
    conversation = "\n".join(
        f"{role.capitalize()}: {collapse_ws(text)[:_LINE_CHARS]}" for role, text in before
    )
    written = await ask_read(
        settings, _SYSTEM, line, conversation or "(none)", PaintingPrompt, max_tokens=160
    )
    prompt = collapse_ws(written.prompt) if written is not None else ""
    return prompt or collapse_ws(line)[:_PROMPT_CHARS]
