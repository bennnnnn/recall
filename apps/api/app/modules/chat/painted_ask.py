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
a note beside the message tells the reply it is coming; on a day whose pictures are used,
or past a spend cap, the note says none comes and a line under the reply says why. No read, a read that asks for none,
a picture the app draws itself, a plan without pictures or painting switched off: as before.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field, field_validator
from redis.exceptions import RedisError

from app.core.aio import settled_result
from app.core.config import Settings
from app.core.redis import get_redis_client
from app.exceptions import RedisUnavailableError
from app.modules.billing import is_paid
from app.modules.billing.entitlements import can_use
from app.modules.chat.decision.referent_read import ask_read, chat_before
from app.modules.chat.drawn_picture import app_draws, read_asks
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt_constants.visuals import (
    PAINTING_NOT_NOW_NOTE,
    PAINTING_UNDER_WAY_NOTE,
)
from app.modules.chat.prompt_photos import holds_a_photo
from app.modules.chat.reply_language import line_language
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.images.generation import AspectRatio
from app.modules.images.reply_picture import ReplyPicture
from app.modules.images.shape import asked_shape
from app.services import quota as quota_service
from app.services.quota import counters
from app.services.text.text_normalize import collapse_ws

if TYPE_CHECKING:
    from redis.asyncio import Redis

    from app.models.orm import User
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext

_SYSTEM = (
    "The user's latest message asks for a picture to be painted. Write the prompt an image "
    "model paints it from, in English, whatever language the message is in: what the "
    "picture shows (its subject, what they wear or do, the setting, the style), in one or "
    "two sentences, from the message and, for a word like it or that, the conversation. "
    "Leave out the request itself, who it is for and why. A message that names nothing to "
    'paint ("can you make images?", "make me a picture") has the prompt ""; one that leaves '
    'the choice to you ("draw anything", "surprise me") has one you choose. Then name the '
    "picture in two to "
    "six words in the language of the user's message, as a caption would. Then the shape "
    "the message asks the picture to be, from its own words in any language: tall (a phone's "
    "lock or home screen, a story, a reel, vertical), portrait (portrait mode or format, the "
    "frame a painting of a person is drawn in), wide (a desktop or laptop background, a "
    "banner, a header, landscape, horizontal), square (a profile picture, an avatar, an icon, "
    'square), or none when it names no shape or screen. For it or that ("now make it orange"), '
    "the shape the earlier picture in the conversation was asked for. Words about what is in "
    "the picture "
    "(a tall giraffe, wide eyes) are none. Reply with JSON only: "
    '{"prompt": "...", "label": "...", "shape": "tall" | "portrait" | "wide" | "square" | '
    '"none"}.'
)
# The shape the reading names, as the provider takes it.
_SHAPES: dict[str, AspectRatio] = {
    "tall": "9:16",
    "portrait": "3:4",
    "wide": "16:9",
    "square": "1:1",
}
_SHAPE_WORDS = frozenset(_SHAPES) | {"none"}
# The last exchanges, each line cut: enough to say what "it" is.
_MESSAGES = 4
_LINE_CHARS = 300
_PROMPT_CHARS = 600
_MESSAGE_CHARS = 2000
_LABEL_CHARS = 80


class PaintingPrompt(BaseModel):
    prompt: str = Field(default="", max_length=_PROMPT_CHARS)
    # The picture named in the user's language, for the line under a reply it misses.
    label: str = Field(default="", max_length=_LABEL_CHARS)
    # The shape the message asks for, in any language ("para mi pantalla de bloqueo"): the
    # English words' reader (``images.shape``) finds none there, and the picture came back
    # square (review 2 of #3042).
    shape: Literal["tall", "portrait", "wide", "square", "none"] = "none"

    @field_validator("shape", mode="before")
    @classmethod
    def _any_other_shape_is_none(cls, value: object) -> str:
        """A shape the model words its own way ("Tall", "vertical", null) costs only the
        shape, never the prompt and label beside it (review of #3045)."""
        word = str(value or "").strip().lower()
        return word if word in _SHAPE_WORDS else "none"


def asks_for_a_painting(ctx: StreamContext, settings: Settings, read: TurnDecision | None) -> bool:
    """The read says the message asks for an imagined picture, nothing has answered it with
    one yet, the app draws no picture in its place, and this user may have one painted."""
    if read is None or not read_asks(read, "image") or app_draws(read, ctx.verified_subject):
        return False
    if ctx.reply_picture is not None or ctx.picture_declined:
        return False
    if holds_a_photo(ctx.prompt_messages):
        # "conviérteme en un superhéroe" under a selfie, or after one an earlier turn sent
        # (put back into its own message): a painting from text alone would hand over a
        # stranger as them; the chat turn never paints over a photo the model sees.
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
    user = ctx.user
    line = ctx.user_message_content or ""
    painting = await _painting_prompt(settings, line, ctx.recent_messages or [])
    if painting is None:
        return
    prompt, label, shape = painting
    language = line_language(line, user.locale)
    try:
        refusal = await not_now(settings, user, get_redis_client())
    except (RedisUnavailableError, RedisError):
        # The day's pictures or the spend can't be read: no painting, the reply as before.
        return
    # A painting above the reply, never a looked-up photo beside it.
    ctx.no_answer_photo = True
    if refusal is not None:
        note_prompt_rule("read.paints_not_now")
        ctx.reply_picture = ReplyPicture.refused(label, refusal, language, paid=is_paid(user))
        ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, PAINTING_NOT_NOW_NOTE)
        return
    note_prompt_rule("read.paints")
    ctx.reply_picture = ReplyPicture.start(
        settings,
        user=user,
        chat_id=ctx.chat_id,
        prompt=prompt,
        language=language,
        subject=label,
        # The reading's shape (``_painting_prompt``): the English reader would also hear another
        # question's words ("… also, how do I change my lock screen?", review 2 of #3045).
        aspect_ratio=shape,
    )
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, PAINTING_UNDER_WAY_NOTE)


async def not_now(settings: Settings, user: User, redis: Redis) -> str | None:
    """Generation's code when the picture cannot be painted today (its day's pictures used,
    a spend cap reached), read before the reply says one is coming; else None."""
    if not counters.unlimited("image_generation", user, settings):
        taken = await counters.used("image_generation", redis, user.id)
        if taken >= counters.limit("image_generation", user, settings):
            return "daily_limit"
    if await quota_service.global_spend_exceeded(redis, settings):
        return "user_spend_cap" if quota_service.user_spend_reached() else "spend_cap"
    return None


async def _painting_prompt(
    settings: Settings, line: str, recent: list[object]
) -> tuple[str, str, AspectRatio | None] | None:
    """What to paint, as a fast model writes it, the picture's name in the user's words and
    the shape the message asks for; the message itself for both when there is no answer (an
    image model reads every language), and no shape. None when it names nothing to paint:
    "can you make images?" used one of the day's pictures (live, 2026-12-28)."""
    before = chat_before(recent, line)[-_MESSAGES:]
    conversation = "\n".join(
        f"{role.capitalize()}: {collapse_ws(text)[:_LINE_CHARS]}" for role, text in before
    )
    written = await ask_read(
        settings,
        _SYSTEM,
        line,
        conversation or "(none)",
        PaintingPrompt,
        # The shape comes last: a reply cut short would lose it and the JSON.
        max_tokens=260,
        # The whole message: a story that ends "… hazme un dibujo de un gato astronauta".
        line_chars=_MESSAGE_CHARS,
    )
    prompt = collapse_ws(written.prompt) if written is not None else ""
    if written is not None and not prompt:
        return None
    label = collapse_ws(written.label) if written is not None else ""
    # The reading decides the shape: it reads the picture's own words in any language. With
    # no reading, the English words do (``images.shape``).
    shape = (
        _SHAPES.get(written.shape)
        if written is not None
        else asked_shape(_shape_words(line, settings))
    )
    return prompt or collapse_ws(line)[:_PROMPT_CHARS], label or _short(line), shape


def _shape_words(line: str, settings: Settings) -> str:
    from app.modules.chat.turn_intercepts import picture_shape_words

    return picture_shape_words(line, settings)


def _short(line: str) -> str:
    """The message, cut at a word to a caption's length."""
    text = collapse_ws(line)
    if len(text) <= _LABEL_CHARS:
        return text
    return text[:_LABEL_CHARS].rsplit(" ", 1)[0] + "…"
